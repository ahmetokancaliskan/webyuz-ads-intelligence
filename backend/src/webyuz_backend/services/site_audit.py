"""Web site audit (Phase 6, ADR-023): fetch a client's site and ad landing pages
safely, read static HTML facts, evaluate WEB rules.

Runs in a background thread (inline in tests). One request at a time with a
short pause between requests; at most ``MAX_REQUESTS`` per run. Nothing is
submitted to the site (GET only, no forms, no JavaScript).
"""

from __future__ import annotations

import threading
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from typing import Any
from urllib.parse import urlsplit, urlunsplit
from urllib.robotparser import RobotFileParser

import httpx
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from webyuz_backend.db.base import utcnow
from webyuz_backend.db.models import (
    AccountAccess,
    Ad,
    CampaignDailyMetric,
    Client,
    ConversionAction,
    GoogleAdsAccount,
    GoogleConnection,
    SiteAudit,
    SitePage,
)
from webyuz_backend.integrations import pagespeed
from webyuz_backend.integrations.google_auth.oauth import ANALYTICS_SCOPE, TAGMANAGER_SCOPE
from webyuz_backend.integrations.google_auth.runtime import GoogleRuntime
from webyuz_backend.integrations.google_measurement import MeasurementClient, MeasurementError
from webyuz_backend.logging_setup import get_logger
from webyuz_backend.schemas.credentials import CredentialKind
from webyuz_backend.sectors import definition_for
from webyuz_backend.services.credentials import CredentialService
from webyuz_backend.services.errors import ConflictError, NotFoundError, ServiceError
from webyuz_backend.services.google_connections import GoogleConnectionService
from webyuz_backend.vault.store import SecretStore, SecretStoreError
from webyuz_backend.webaudit.html_facts import PageFacts, extract, normalize
from webyuz_backend.webaudit.measurement import MeasurementContext, evaluate_measurement
from webyuz_backend.webaudit.rules import (
    WEBPAGE_CONVERSION_TYPES,
    Page,
    SiteContext,
    evaluate,
    evaluate_pagespeed,
)
from webyuz_backend.webaudit.safe_http import (
    USER_AGENT,
    BlockedURLError,
    FetchResult,
    check_url,
    fetch,
)

log = get_logger("webyuz.site_audit")

MAX_SITE_PAGES = 10
MAX_AD_URLS = 15
MAX_REQUESTS = 30
PAUSE_S = 0.5
_SKIP_EXT = (
    ".pdf",
    ".jpg",
    ".jpeg",
    ".png",
    ".gif",
    ".webp",
    ".svg",
    ".zip",
    ".doc",
    ".docx",
    ".xls",
    ".xlsx",
    ".mp4",
    ".mp3",
    ".css",
    ".js",
    ".xml",
    ".ico",
)
OPEN = ("queued", "running")

HttpFactory = Callable[[], httpx.Client]


def _site_root(url: str) -> str:
    p = urlsplit(url)
    return urlunsplit((p.scheme, p.netloc, "/", "", ""))


def _host(url: str) -> str:
    h = (urlsplit(url).hostname or "").lower()
    return h[4:] if h.startswith("www.") else h


def start_audit(
    session: Session, client_id: str, *, pagespeed: bool = False, measurement: bool = False
) -> SiteAudit:
    client = session.get(Client, client_id)
    if client is None:
        raise NotFoundError("Müşteri bulunamadı.", code="client_not_found")
    account_id = client.profile.ads_account_id if client.profile else None
    if not client.website and not account_id:
        raise ServiceError("Müşterinin web sitesi veya bağlı reklam hesabı yok.", code="no_website")
    if client.website:
        try:
            check_url(client.website)
        except BlockedURLError as exc:
            raise ServiceError(
                "Web sitesi adresi denetlenemez.", code=f"blocked:{exc.code}"
            ) from None
    running = session.scalar(
        select(SiteAudit.id).where(SiteAudit.client_id == client.id, SiteAudit.status.in_(OPEN))
    )
    if running:
        raise ConflictError("Bu müşteri için denetim sürüyor.", code="audit_running")
    audit = SiteAudit(
        client_id=client.id,
        ads_account_id=account_id,
        start_url=client.website,
        with_pagespeed=pagespeed,
        with_measurement=measurement,
    )
    session.add(audit)
    session.flush()
    return audit


def get_audit(session: Session, audit_id: str) -> SiteAudit:
    session.expire_all()  # the worker may have finished in another session
    audit = session.get(SiteAudit, audit_id)
    if audit is None:
        raise NotFoundError("Denetim bulunamadı.", code="site_audit_not_found")
    return audit


def latest_audit(session: Session, client_id: str) -> SiteAudit | None:
    return session.scalar(
        select(SiteAudit)
        .where(SiteAudit.client_id == client_id)
        .order_by(SiteAudit.created_at.desc())
        .limit(1)
    )


class SiteAuditWorker:
    def __init__(
        self,
        session_factory: Callable[[], Session],
        http_factory: HttpFactory,
        store: SecretStore | None = None,
        service_name: str = "",
        *,
        runtime: GoogleRuntime | None = None,
        inline: bool = False,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._session_factory = session_factory
        self._runtime = runtime
        self._http_factory = http_factory
        self._store = store
        self._service_name = service_name
        self._sleep = sleep
        self._inline = inline
        self._executor = None if inline else ThreadPoolExecutor(1, thread_name_prefix="site")
        self._lock = threading.Lock()

    def submit(self, audit_id: str) -> None:
        if self._executor is None:
            self.run(audit_id)
        else:
            self._executor.submit(self.run, audit_id)

    def shutdown(self) -> None:
        if self._executor is not None:
            self._executor.shutdown(wait=False, cancel_futures=True)

    @staticmethod
    def mark_interrupted(session_factory: Callable[[], Session]) -> int:
        session = session_factory()
        try:
            rows = list(session.scalars(select(SiteAudit).where(SiteAudit.status.in_(OPEN))))
            for a in rows:
                a.status, a.error_code, a.finished_at = "failed", "interrupted", utcnow()
            session.commit()
            return len(rows)
        finally:
            session.close()

    def run(self, audit_id: str) -> None:
        session = self._session_factory()
        try:
            with self._lock:
                self._run(session, audit_id)
        except Exception as exc:
            session.rollback()
            log.error("site_audit.crashed", audit_id=audit_id, error_type=type(exc).__name__)
            a = session.get(SiteAudit, audit_id)
            if a is not None and a.status in OPEN:
                a.status, a.error_code, a.finished_at = "failed", "internal_error", utcnow()
                session.commit()
        finally:
            session.close()

    # ------------------------------------------------------------------
    def _run(self, session: Session, audit_id: str) -> None:
        audit = session.get(SiteAudit, audit_id)
        if audit is None or audit.status != "queued":
            return
        audit.status, audit.started_at = "running", utcnow()
        session.commit()
        client = session.get(Client, audit.client_id)
        assert client is not None  # noqa: S101  # nosec B101 (FK cascade)
        cache: dict[str, FetchResult] = {}
        pages: list[Page] = []
        with self._http_factory() as http:

            def get(url: str) -> FetchResult:
                key = normalize(url)
                if key not in cache:
                    if len(cache) >= MAX_REQUESTS:
                        raise _BudgetDoneError
                    if cache:
                        self._sleep(PAUSE_S)
                    cache[key] = fetch(http, url)
                return cache[key]

            try:
                if audit.start_url:
                    self._crawl_site(audit.start_url, get, pages)
                for url in self._ad_urls(session, audit.ads_account_id):
                    r = get(url)
                    pages.append(Page("ad", r, _facts(r)))
            except _BudgetDoneError:
                pass
            if audit.with_pagespeed:
                audit.pagespeed = self._pagespeed(session, http, pages)
            if audit.with_measurement:
                audit.measurement = self._measurement(session, http, client, audit)
        ctx = self._context(session, client, audit.ads_account_id)
        findings = evaluate(pages, ctx)
        if audit.pagespeed:
            findings += evaluate_pagespeed(audit.pagespeed.get("pages", []))
        if audit.measurement:
            findings += evaluate_measurement(
                audit.measurement, self._measurement_context(session, audit.ads_account_id, ctx)
            )
        order = ["critical", "high", "medium", "low", "info"]
        findings.sort(key=lambda x: (order.index(x.severity), x.rule_id, x.url))
        for i, p in enumerate(pages):
            r = p.fetch
            audit.pages.append(
                SitePage(
                    position=i,
                    source=p.source,
                    is_home=p.is_home,
                    url=r.url[:2048],
                    final_url=r.final_url[:2048],
                    status_code=r.status_code,
                    error_code=r.error_code,
                    redirects=r.redirects[:6],
                    elapsed_ms=r.elapsed_ms,
                    bytes=r.bytes,
                    facts=p.facts.as_dict() if p.facts else None,
                )
            )
        audit.findings = [f.as_dict() for f in findings]
        audit.requests = len(cache)
        audit.status, audit.finished_at = "succeeded", utcnow()
        if not pages:
            audit.status, audit.error_code = "failed", "nothing_to_check"
        session.commit()
        log.info("site_audit.done", audit_id=audit.id, pages=len(pages), findings=len(findings))

    def _pagespeed(self, session: Session, http: httpx.Client, pages: list[Page]) -> dict[str, Any]:
        """Home page (mobile + desktop) and the first working ad landing page (mobile)."""
        key = self._psi_key(session)
        targets: list[tuple[str, tuple[str, ...]]] = []
        home = next((p for p in pages if p.is_home and _page_ok(p)), None)
        if home:
            targets.append((home.fetch.final_url, ("MOBILE", "DESKTOP")))
        ad = next((p for p in pages if p.source == "ad" and _page_ok(p)), None)
        if ad and (not home or normalize(ad.fetch.final_url) != normalize(home.fetch.final_url)):
            targets.append((ad.fetch.final_url, ("MOBILE",)))
        out: list[dict[str, Any]] = []
        error: str | None = None
        for url, strategies in targets:
            entry: dict[str, Any] = {"url": url}
            for strategy in strategies:
                try:
                    entry[strategy.lower()] = pagespeed.run(http, url, strategy, key)
                except pagespeed.PageSpeedError as exc:
                    entry[f"{strategy.lower()}_error"] = exc.code
                    if exc.code in ("psi_quota_exceeded",) or exc.code.startswith("psi_rejected"):
                        error = exc.code
                        break
            out.append(entry)
            if error:
                break
        return {"pages": out, "error": error, "with_key": key is not None}

    # -- GA4 + Tag Manager (ADR-024) ----------------------------------------
    def _measurement(
        self, session: Session, http: httpx.Client, client: Client, audit: SiteAudit
    ) -> dict[str, Any]:
        profile = client.profile
        ga4_id = profile.ga4_property_id if profile else None
        gtm_id = (profile.gtm_container_id or "").upper() if profile else ""
        out: dict[str, Any] = {
            "ga4_property_id": ga4_id,
            "gtm_container_id": gtm_id or None,
            "ga4": None,
            "ga4_error": None,
            "gtm": None,
            "gtm_error": None,
            "requests": 0,
        }
        if not ga4_id and not gtm_id:
            out["skipped"] = "no_ids"
            return out
        if self._store is None or self._runtime is None:
            out["skipped"] = "secure_store_unavailable"
            return out
        svc = GoogleConnectionService(session, self._store, self._service_name, self._runtime)
        if ga4_id:
            out["ga4"], out["ga4_error"] = self._ga4(
                session, svc, http, ga4_id, audit.ads_account_id, out
            )
        if gtm_id:
            out["gtm"], out["gtm_error"] = self._gtm(
                session, svc, http, gtm_id, audit.ads_account_id, client.id, out
            )
        session.commit()  # keep refreshed scope lists / reauth states
        return out

    def _clients_for(
        self,
        session: Session,
        svc: GoogleConnectionService,
        http: httpx.Client,
        scope: str,
        account_id: str | None,
    ) -> tuple[list[tuple[str, MeasurementClient]], str | None]:
        """Measurement clients for each active connection that granted ``scope``;
        connections with access to the client's Ads account come first."""
        conns = [
            c
            for c in session.scalars(select(GoogleConnection).order_by(GoogleConnection.email))
            if c.status == "active" and scope in (c.granted_scopes or [])
        ]
        if not conns:
            return [], "scope_missing"
        near: set[str] = set()
        if account_id:
            near = set(
                session.scalars(
                    select(AccountAccess.connection_id).where(
                        AccountAccess.ads_account_id == account_id
                    )
                )
            )
        conns.sort(key=lambda c: c.id not in near)
        clients: list[tuple[str, MeasurementClient]] = []
        last_error: str | None = None
        for c in conns:
            try:
                token, scopes = svc.access_token(c.id)
            except ServiceError as exc:
                last_error = exc.code
                continue
            if scope in scopes:
                clients.append((c.email, MeasurementClient(http, token, sleep=self._sleep)))
            else:
                last_error = "scope_missing"
        return clients, (None if clients else last_error)

    def _ga4(
        self,
        session: Session,
        svc: GoogleConnectionService,
        http: httpx.Client,
        property_id: str,
        account_id: str | None,
        out: dict[str, Any],
    ) -> tuple[dict[str, Any] | None, str | None]:
        clients, error = self._clients_for(session, svc, http, ANALYTICS_SCOPE, account_id)
        for email, mc in clients:
            try:
                key_events = mc.ga4_key_events(property_id)
                links = mc.ga4_ads_links(property_id)
                traffic = mc.ga4_traffic(property_id)
            except MeasurementError as exc:
                error = exc.code
                if exc.code == "permission_denied":
                    continue  # another connected account may have access
                break
            finally:
                out["requests"] += mc.requests
                mc.requests = 0
            return {
                "property_id": property_id,
                "via": email,
                "key_events": key_events,
                "ads_links": links,
                "traffic": traffic,
            }, None
        return None, error

    def _gtm(
        self,
        session: Session,
        svc: GoogleConnectionService,
        http: httpx.Client,
        public_id: str,
        account_id: str | None,
        client_id: str,
        out: dict[str, Any],
    ) -> tuple[dict[str, Any] | None, str | None]:
        clients, error = self._clients_for(session, svc, http, TAGMANAGER_SCOPE, account_id)
        known = self._known_gtm_path(session, client_id, public_id)
        for email, mc in clients:
            try:
                container: dict[str, Any] | None = None
                if known:
                    container = {
                        "path": known,
                        "public_id": public_id,
                        "name": "",
                        "usage_context": [],
                    }
                else:
                    container = mc.gtm_find_container(public_id)
                if container is None:
                    error = "container_not_found"
                    continue
                try:
                    live = mc.gtm_live_version(str(container["path"]))
                except MeasurementError as exc:
                    if exc.code == "not_found":
                        return {**container, "via": email, "live": None}, "no_live_version"
                    raise
            except MeasurementError as exc:
                error = exc.code
                if exc.code == "permission_denied":
                    known = None  # cached path belongs to another account; search again
                    continue
                break
            finally:
                out["requests"] += mc.requests
                mc.requests = 0
            return {**container, "via": email, "live": live}, None
        return None, error

    @staticmethod
    def _known_gtm_path(session: Session, client_id: str, public_id: str) -> str | None:
        """Reuse the container path found by an earlier audit (Tag Manager API is
        limited to 0.25 requests per second per project)."""
        for m in session.scalars(
            select(SiteAudit.measurement)
            .where(SiteAudit.client_id == client_id, SiteAudit.status == "succeeded")
            .order_by(SiteAudit.created_at.desc())
            .limit(5)
        ):
            gtm = (m or {}).get("gtm") or {}
            if gtm.get("public_id") == public_id and isinstance(gtm.get("path"), str):
                return str(gtm["path"])
        return None

    @staticmethod
    def _measurement_context(
        session: Session, account_id: str | None, site: SiteContext
    ) -> MeasurementContext:
        customer_id: str | None = None
        clicks = 0
        if account_id:
            acc = session.get(GoogleAdsAccount, account_id)
            customer_id = acc.customer_id if acc else None
            since = (utcnow() - timedelta(days=28)).date()
            clicks = int(
                session.scalar(
                    select(func.coalesce(func.sum(CampaignDailyMetric.clicks), 0)).where(
                        CampaignDailyMetric.ads_account_id == account_id,
                        CampaignDailyMetric.date >= since,
                    )
                )
                or 0
            )
        return MeasurementContext(customer_id, clicks, site.has_webpage_conversions)

    def _psi_key(self, session: Session) -> str | None:
        if self._store is None:
            return None
        try:
            return CredentialService(
                session, self._store, self._service_name
            ).read_for_internal_use(CredentialKind.PAGESPEED_API_KEY)
        except (SecretStoreError, ServiceError):
            return None

    def _crawl_site(self, start: str, get: Callable[[str], FetchResult], pages: list[Page]) -> None:
        home = get(start)
        facts = _facts(home)
        pages.append(Page("site", home, facts, is_home=True))
        if facts is None or home.error_code:
            return
        robots = RobotFileParser()
        robots_txt = get(_site_root(home.final_url) + "robots.txt")
        ok = robots_txt.status_code == 200 and robots_txt.error_code is None
        robots.parse(_text_lines(robots_txt) if ok else [])  # no robots.txt: all allowed
        seen = {normalize(start), normalize(home.final_url)}
        candidates = sorted(
            (u for u in facts.internal_links if u not in seen and _crawlable(u)),
            key=lambda u: (u.count("/"), len(u)),
        )
        for url in candidates:
            if len(pages) >= MAX_SITE_PAGES:
                break
            if not robots.can_fetch(USER_AGENT, url):
                continue
            seen.add(url)
            r = get(url)
            pages.append(Page("site", r, _facts(r)))

    @staticmethod
    def _ad_urls(session: Session, account_id: str | None) -> list[str]:
        if not account_id:
            return []
        out: dict[str, str] = {}
        for urls in session.scalars(
            select(Ad.final_urls).where(Ad.ads_account_id == account_id, Ad.status == "ENABLED")
        ):
            for u in urls or []:
                if isinstance(u, str) and u.startswith(("http://", "https://")):
                    out.setdefault(normalize(u), u)
            if len(out) >= MAX_AD_URLS:
                break
        return list(out.values())[:MAX_AD_URLS]

    @staticmethod
    def _context(session: Session, client: Client, account_id: str | None) -> SiteContext:
        sector = definition_for(session, client.sector_code)
        webpage = False
        if account_id:
            webpage = bool(
                session.scalar(
                    select(ConversionAction.id).where(
                        ConversionAction.ads_account_id == account_id,
                        ConversionAction.status == "ENABLED",
                        ConversionAction.type.in_(WEBPAGE_CONVERSION_TYPES),
                    )
                )
            )
        return SiteContext(
            website_host=_host(client.website) if client.website else None,
            gtm_container_id=client.profile.gtm_container_id if client.profile else None,
            phone_first=bool(sector and sector.phone_first),
            has_webpage_conversions=webpage,
        )


class _BudgetDoneError(Exception):
    pass


def _facts(r: FetchResult) -> PageFacts | None:
    html = "html" in (r.content_type or "").lower()
    return extract(r.body, r.final_url) if r.body and html else None


def _page_ok(p: Page) -> bool:
    return p.fetch.error_code is None and (p.fetch.status_code or 999) < 400


def _crawlable(url: str) -> bool:
    p = urlsplit(url)
    return not p.query and not p.path.lower().endswith(_SKIP_EXT)


def _text_lines(r: FetchResult) -> list[str]:
    return r.body.splitlines() if r.body else []
