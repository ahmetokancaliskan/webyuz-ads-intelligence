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
from typing import Any
from urllib.parse import urlsplit, urlunsplit
from urllib.robotparser import RobotFileParser

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from webyuz_backend.db.base import utcnow
from webyuz_backend.db.models import Ad, Client, ConversionAction, SiteAudit, SitePage
from webyuz_backend.integrations import pagespeed
from webyuz_backend.logging_setup import get_logger
from webyuz_backend.schemas.credentials import CredentialKind
from webyuz_backend.sectors import definition_for
from webyuz_backend.services.credentials import CredentialService
from webyuz_backend.services.errors import ConflictError, NotFoundError, ServiceError
from webyuz_backend.vault.store import SecretStore, SecretStoreError
from webyuz_backend.webaudit.html_facts import PageFacts, extract, normalize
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


def start_audit(session: Session, client_id: str, *, pagespeed: bool = False) -> SiteAudit:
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
        inline: bool = False,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._session_factory = session_factory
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
        ctx = self._context(session, client, audit.ads_account_id)
        findings = evaluate(pages, ctx)
        if audit.pagespeed:
            findings += evaluate_pagespeed(audit.pagespeed.get("pages", []))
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
