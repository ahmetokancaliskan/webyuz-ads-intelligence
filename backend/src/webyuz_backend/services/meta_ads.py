"""Meta Ads, read-only (Phase 8, ADR-030).

The user creates a system user in their own Meta Business Manager, gives it the
``ads_read`` permission on the ad accounts they want, and stores its access
token in Settings (OS vault). The app then:

* discovers the ad accounts the token can see (``/me/adaccounts``),
* syncs, on request, campaign attributes and daily insights (impressions,
  clicks, spend) at account level and campaign level for a recent window,
* reports them per account in the account's own currency.

Nothing here writes to Meta. Amounts are stored as integer micros next to the
account's ISO-4217 code and are never summed across accounts.
"""

from __future__ import annotations

import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import httpx
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from webyuz_backend.db.models import Client, MetaAdAccount, MetaCampaign, MetaDailyMetric
from webyuz_backend.integrations.meta_ads.client import MetaGraphClient
from webyuz_backend.integrations.meta_ads.gateway import (
    MetaApiError,
    MetaGateway,
    MetaIdentity,
    MetaInsightRow,
)
from webyuz_backend.repositories.audit import AuditLogRepository
from webyuz_backend.schemas.credentials import CredentialKind
from webyuz_backend.services.credentials import CredentialService
from webyuz_backend.services.errors import ConflictError, NotFoundError, ServiceError
from webyuz_backend.services.meta_signals import CampaignFacts, MetaSignal, meta_signals
from webyuz_backend.services.settings import load_settings
from webyuz_backend.vault.store import SecretStore

GatewayFactory = Callable[[str], MetaGateway]

ACCOUNT_LEVEL = ""  # campaign_id of account-level rows in meta_daily_metrics
SYNC_DAYS = (7, 30, 90)
MAX_REPORT_DAYS = 400

# Meta "Currency codes": offset 1 = budgets are whole units; every other
# supported currency has offset 100 (budgets in cents / kuruş).
OFFSET_ONE_CURRENCIES = frozenset(
    {"CLP", "COP", "CRC", "HUF", "ISK", "IDR", "JPY", "KRW", "PYG", "TWD", "VND"}
)
ACTIVE_STATUS = 1  # account_status 1 = ACTIVE

_MESSAGES = {
    "meta_token_invalid": "Meta erişim anahtarı geçersiz veya iptal edilmiş.",  # nosec B105 (message)
    "meta_permission_denied": "Meta erişim anahtarının bu hesap için ads_read izni yok.",
    "meta_appsecret_required": (
        "Meta uygulamanızda 'Uygulama Gizli Anahtarı Gerektir' açık; bu sürüm desteklemiyor."
    ),
    "meta_rate_limited": "Meta istek sınırına ulaşıldı. Bir süre sonra tekrar deneyin.",
    "meta_request_too_large": "Meta isteği çok büyük buldu. Daha kısa bir dönem deneyin.",
}


class MetaUpstreamError(ServiceError):
    status_code = 502
    code = "meta_api_failed"


_shared_http: httpx.Client | None = None
_http_lock = threading.Lock()


def default_gateway_factory(token: str) -> MetaGateway:
    global _shared_http
    with _http_lock:
        if _shared_http is None:
            _shared_http = httpx.Client(follow_redirects=False)
        http = _shared_http
    return MetaGraphClient(http, token)


def budget_to_micros(value: int | None, currency: str | None) -> int | None:
    """Meta budgets are in the currency's minimum denomination (offset)."""
    if value is None or currency is None:
        return None
    offset = 1 if currency.upper() in OFFSET_ONE_CURRENCIES else 100
    return value * 1_000_000 // offset


def spend_to_micros(spend: str) -> int:
    """Insights ``spend`` is a decimal string in the account currency."""
    try:
        d = Decimal(spend)
    except InvalidOperation:
        return 0
    if not d.is_finite() or d < 0:
        return 0
    return int((d * 1_000_000).quantize(Decimal(1), rounding=ROUND_HALF_UP))


def account_today(time_zone: str | None, now: datetime) -> date:
    try:
        tz = ZoneInfo(time_zone) if time_zone else UTC
    except (ZoneInfoNotFoundError, ValueError):
        tz = UTC
    return now.astimezone(tz).date()


def _upstream(exc: MetaApiError) -> ServiceError:
    code = exc.code
    message = _MESSAGES.get(code, "Meta API isteği başarısız oldu.")
    return MetaUpstreamError(message, code=code.split(":")[0])


@dataclass(slots=True)
class Totals:
    impressions: int = 0
    clicks: int = 0
    spend_micros: int = 0

    def add(self, impressions: int, clicks: int, spend_micros: int) -> None:
        self.impressions += impressions
        self.clicks += clicks
        self.spend_micros += spend_micros


@dataclass(slots=True)
class CampaignReport:
    campaign_id: str
    campaign: MetaCampaign | None
    totals: Totals


@dataclass(slots=True)
class MetaReport:
    account: MetaAdAccount
    date_from: date
    date_to: date
    coverage_complete: bool
    totals: Totals
    days: list[tuple[date, Totals]] = field(default_factory=list)
    campaigns: list[CampaignReport] = field(default_factory=list)
    signals: list[MetaSignal] = field(default_factory=list)


class MetaAdsService:
    def __init__(
        self,
        session: Session,
        store: SecretStore | None,
        service_name: str,
        factory: GatewayFactory = default_gateway_factory,
    ) -> None:
        self.session = session
        self.credentials = CredentialService(session, store, service_name)
        self.factory = factory
        self.audit = AuditLogRepository(session)

    # -- connection ----------------------------------------------------------------

    def token_configured(self) -> bool:
        if self.credentials.store is None:
            return False
        return (
            self.credentials.refs.get(CredentialKind.META_ACCESS_TOKEN.value, "global") is not None
        )

    def _gateway(self) -> MetaGateway:
        token = self.credentials.read_for_internal_use(CredentialKind.META_ACCESS_TOKEN)
        if not token:
            raise ConflictError(
                "Önce Ayarlar'dan Meta sistem kullanıcısı erişim anahtarını girin.",
                code="meta_token_missing",
            )
        return self.factory(token)

    def verify(self) -> MetaIdentity:
        try:
            identity = self._gateway().me()
        except MetaApiError as exc:
            raise _upstream(exc) from None
        self.audit.record("meta.verify", entity_type="meta", entity_id=identity.id[:64])
        return identity

    def accounts(self) -> list[MetaAdAccount]:
        stmt = select(MetaAdAccount).order_by(
            MetaAdAccount.visible.desc(), MetaAdAccount.name, MetaAdAccount.id
        )
        return list(self.session.scalars(stmt))

    def get(self, account_id: str) -> MetaAdAccount:
        account = self.session.get(MetaAdAccount, account_id)
        if account is None:
            raise NotFoundError("Meta reklam hesabı bulunamadı.", code="meta_account_not_found")
        return account

    def discover(self, now: datetime) -> list[MetaAdAccount]:
        try:
            rows = self._gateway().ad_accounts()
        except MetaApiError as exc:
            raise _upstream(exc) from None
        seen: set[str] = set()
        for r in rows:
            if r.id in seen:
                continue
            seen.add(r.id)
            account = self.session.get(MetaAdAccount, r.id)
            if account is None:
                account = MetaAdAccount(id=r.id, account_id=r.account_id)
                self.session.add(account)
            account.name = (r.name or "")[:255] or None
            account.currency_code = (r.currency or "")[:3].upper() or None
            account.time_zone = (r.timezone_name or "")[:64] or None
            account.account_status = r.account_status
            account.disable_reason = r.disable_reason
            account.business_name = (r.business_name or "")[:255] or None
            account.visible = True
            account.last_seen_at = now
        for account in self.session.scalars(select(MetaAdAccount)):
            if account.id not in seen:
                account.visible = False
        self.session.flush()
        self.audit.record("meta.discover", entity_type="meta", details={"accounts": len(seen)})
        return self.accounts()

    def set_client(self, account_id: str, client_id: str | None) -> MetaAdAccount:
        account = self.get(account_id)
        if client_id is not None and self.session.get(Client, client_id) is None:
            raise NotFoundError("Müşteri bulunamadı.", code="client_not_found")
        account.client_id = client_id
        self.session.flush()
        self.audit.record("meta.assign_client", entity_type="meta_account", entity_id=account.id)
        return account

    # -- sync ------------------------------------------------------------------------

    def sync(self, account_id: str, days: int, now: datetime) -> MetaAdAccount:
        if days not in SYNC_DAYS:
            raise ServiceError("Geçersiz dönem.", code="invalid_sync_days")
        account = self.get(account_id)
        if not account.visible:
            raise ConflictError(
                "Bu hesap erişim anahtarıyla artık görünmüyor.", code="meta_account_not_visible"
            )
        gateway = self._gateway()
        until = account_today(account.time_zone, now)
        since = until - timedelta(days=days - 1)
        try:
            campaigns = gateway.campaigns(account.id)
            account_rows = self._insights(gateway, account.id, "account", since, until)
            campaign_rows = self._insights(gateway, account.id, "campaign", since, until)
        except MetaApiError as exc:
            account.last_sync_status = "failed"
            account.last_sync_error = exc.code[:120]
            account.last_synced_at = now
            self.audit.record(
                "meta.sync_failed",
                entity_type="meta_account",
                entity_id=account.id,
                details={"code": exc.code[:120]},
            )
            self.session.commit()
            raise _upstream(exc) from None

        self.session.execute(delete(MetaCampaign).where(MetaCampaign.meta_account_id == account.id))
        for c in {c.id: c for c in campaigns}.values():
            self.session.add(
                MetaCampaign(
                    meta_account_id=account.id,
                    campaign_id=c.id[:32],
                    name=(c.name or "")[:400] or None,
                    status=(c.status or "")[:32] or None,
                    effective_status=(c.effective_status or "")[:32] or None,
                    objective=(c.objective or "")[:64] or None,
                    daily_budget_micros=budget_to_micros(c.daily_budget, account.currency_code),
                    lifetime_budget_micros=budget_to_micros(
                        c.lifetime_budget, account.currency_code
                    ),
                )
            )
        self.session.execute(
            delete(MetaDailyMetric).where(
                MetaDailyMetric.meta_account_id == account.id,
                MetaDailyMetric.date >= since,
                MetaDailyMetric.date <= until,
            )
        )
        merged: dict[tuple[str, date], Totals] = {}
        for row in [*account_rows, *campaign_rows]:
            if row.date < since or row.date > until:
                continue
            key = ((row.campaign_id or ACCOUNT_LEVEL)[:32], row.date)
            merged.setdefault(key, Totals()).add(
                row.impressions, row.clicks, spend_to_micros(row.spend)
            )
        for (campaign_id, day), t in merged.items():
            self.session.add(
                MetaDailyMetric(
                    meta_account_id=account.id,
                    campaign_id=campaign_id,
                    date=day,
                    impressions=t.impressions,
                    clicks=t.clicks,
                    spend_micros=t.spend_micros,
                )
            )
        account.synced_from = min(account.synced_from or since, since)
        account.synced_to = max(account.synced_to or until, until)
        account.last_sync_status = "ok"
        account.last_sync_error = None
        account.last_synced_at = now
        self.session.flush()
        self.audit.record(
            "meta.sync",
            entity_type="meta_account",
            entity_id=account.id,
            details={"days": days, "rows": len(merged), "campaigns": len(campaigns)},
        )
        return account

    def _insights(
        self, gateway: MetaGateway, account_id: str, level: str, since: date, until: date
    ) -> list[MetaInsightRow]:
        """Fetch daily insights; halves the range when Meta finds it too large."""
        try:
            return gateway.daily_insights(account_id, level, since, until)
        except MetaApiError as exc:
            if exc.code != "meta_request_too_large" or since >= until:
                raise
        middle = since + (until - since) // 2
        return [
            *self._insights(gateway, account_id, level, since, middle),
            *self._insights(gateway, account_id, level, middle + timedelta(days=1), until),
        ]

    # -- report ----------------------------------------------------------------------

    def report(self, account_id: str, date_from: date, date_to: date) -> MetaReport:
        if date_from > date_to or (date_to - date_from).days >= MAX_REPORT_DAYS:
            raise ServiceError("Geçersiz tarih aralığı.", code="invalid_date_range")
        account = self.get(account_id)
        coverage = (
            account.synced_from is not None
            and account.synced_to is not None
            and account.synced_from <= date_from
            and account.synced_to >= date_to
        )
        rows = self.session.scalars(
            select(MetaDailyMetric).where(
                MetaDailyMetric.meta_account_id == account.id,
                MetaDailyMetric.date >= date_from,
                MetaDailyMetric.date <= date_to,
            )
        ).all()
        campaigns = {
            c.campaign_id: c
            for c in self.session.scalars(
                select(MetaCampaign).where(MetaCampaign.meta_account_id == account.id)
            )
        }
        totals = Totals()
        days: dict[date, Totals] = {}
        per_campaign: dict[str, Totals] = {}
        campaign_days: dict[str, dict[date, int]] = {}
        for r in rows:
            if r.campaign_id == ACCOUNT_LEVEL:
                totals.add(r.impressions, r.clicks, r.spend_micros)
                days.setdefault(r.date, Totals()).add(r.impressions, r.clicks, r.spend_micros)
            else:
                per_campaign.setdefault(r.campaign_id, Totals()).add(
                    r.impressions, r.clicks, r.spend_micros
                )
                days_of = campaign_days.setdefault(r.campaign_id, {})
                days_of[r.date] = days_of.get(r.date, 0) + r.impressions
        for cid in campaigns:
            per_campaign.setdefault(cid, Totals())
        ordered = sorted(
            per_campaign.items(),
            key=lambda kv: (-kv[1].spend_micros, -kv[1].impressions, kv[0]),
        )
        facts = [
            CampaignFacts(
                campaign_id=cid,
                objective=campaigns[cid].objective if cid in campaigns else None,
                effective_status=campaigns[cid].effective_status if cid in campaigns else None,
                impressions=t.impressions,
                clicks=t.clicks,
                spend_micros=t.spend_micros,
                days=campaign_days.get(cid, {}),
            )
            for cid, t in ordered
        ]
        signals = meta_signals(
            account_status=account.account_status,
            impressions=totals.impressions,
            clicks=totals.clicks,
            spend_micros=totals.spend_micros,
            campaigns=facts,
            date_from=date_from,
            date_to=date_to,
            coverage_complete=coverage,
        )
        return MetaReport(
            account=account,
            date_from=date_from,
            date_to=date_to,
            coverage_complete=coverage,
            totals=totals,
            days=sorted(days.items()),
            campaigns=[CampaignReport(cid, campaigns.get(cid), t) for cid, t in ordered],
            signals=signals,
        )


def utc_now() -> datetime:
    return datetime.now(UTC)


AUTO_SYNC_DAYS = 30
AUTO_SYNC_MAX_ACCOUNTS = 10
# These codes concern the token or the app, not one account: stop the whole tick.
_STOP_TICK_CODES = frozenset({"meta_token_invalid", "meta_appsecret_required", "meta_rate_limited"})


class MetaAutoSync:
    """Scheduled Meta sync (ADR-031). Follows the Google auto-sync settings.

    Runs only when ``auto_sync_enabled`` is on and a Meta token is stored. An
    account is due when its last attempt (success or failure) is older than
    ``auto_sync_interval_hours``; at most ``AUTO_SYNC_MAX_ACCOUNTS`` per tick,
    never-synced first. Only reads; nothing is written to Meta.
    """

    def __init__(
        self,
        session_factory: Callable[[], Session],
        store: SecretStore | None,
        service_name: str,
        factory: GatewayFactory = default_gateway_factory,
    ) -> None:
        self._session_factory = session_factory
        self._store = store
        self._service_name = service_name
        self._factory = factory
        self._lock = threading.Lock()

    def tick(self, now: datetime | None = None) -> list[str]:
        """Sync due accounts; returns the ids that were attempted."""
        if not self._lock.acquire(blocking=False):
            return []
        try:
            now = now or utc_now()
            with self._session_factory() as session:
                settings = load_settings(session)
                svc = MetaAdsService(session, self._store, self._service_name, self._factory)
                if not settings.auto_sync_enabled or not svc.token_configured():
                    return []
                cutoff = now - timedelta(hours=settings.auto_sync_interval_hours)
                due = [
                    a
                    for a in svc.accounts()
                    if a.visible and (a.last_synced_at is None or _aware(a.last_synced_at) < cutoff)
                ]
                due.sort(
                    key=lambda a: (a.last_synced_at is not None, _aware(a.last_synced_at or now))
                )
                attempted: list[str] = []
                for account in due[:AUTO_SYNC_MAX_ACCOUNTS]:
                    attempted.append(account.id)
                    try:
                        svc.sync(account.id, AUTO_SYNC_DAYS, now)
                        session.commit()
                    except ServiceError as exc:
                        session.rollback()
                        if exc.code in _STOP_TICK_CODES:
                            break
                return attempted
        finally:
            self._lock.release()


def _aware(dt: datetime) -> datetime:
    """SQLite returns naive datetimes; they are stored as UTC."""
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=UTC)
