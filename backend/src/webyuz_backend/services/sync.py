"""Google Ads read-only sync: job queue, operation budget, retries, upserts.

* One job = one account, one date window. A job is never run twice at once
  for the same account (enqueue skips accounts with an open job).
* Every API request is counted; a job will not start if it would exceed the
  rolling 24 h operation budget (``ads_daily_operation_budget``).
* Daily metrics in the window are replaced atomically, so re-running a sync
  is idempotent. The last 3 days are always re-read (conversion lag).
"""

from __future__ import annotations

import random
import threading
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from webyuz_backend.db.base import utcnow
from webyuz_backend.db.models import (
    AccountAccess,
    Ad,
    AdDailyMetric,
    AdGroup,
    Campaign,
    CampaignDailyMetric,
    ChangeEvent,
    ConversionAction,
    GoogleAdsAccount,
    GoogleConnection,
    InvalidClickDailyMetric,
    Keyword,
    KeywordDailyMetric,
    LocationDailyMetric,
    SearchTermDailyMetric,
    SegmentDailyMetric,
    SyncJob,
)
from webyuz_backend.integrations.google_ads.gateway import (
    AdDayRow,
    AdGroupRow,
    AdRow,
    AdsCredentials,
    AdsError,
    AdsGateway,
    ConversionActionRow,
    InvalidClickDayRow,
    KeywordDayRow,
    KeywordRow,
    LocationDayRow,
    MetricValues,
    SearchTermDayRow,
    SegmentDayRow,
)
from webyuz_backend.integrations.google_auth.runtime import GoogleRuntime
from webyuz_backend.logging_setup import get_logger
from webyuz_backend.repositories.audit import AuditLogRepository
from webyuz_backend.repositories.secret_refs import SecretRefRepository
from webyuz_backend.schemas.credentials import CredentialKind
from webyuz_backend.services.credentials import CredentialService
from webyuz_backend.services.errors import ConflictError, NotFoundError
from webyuz_backend.services.settings import load_settings
from webyuz_backend.vault.store import SecretStore

log = get_logger("webyuz.sync")

CONVERSION_LAG_DAYS = 3
# campaigns, campaign metrics, ad groups, keywords, keyword metrics, search terms,
# ads, ad metrics, conversion actions, hour/device metrics, user location, geographic,
# invalid clicks
OPS_PER_ACCOUNT_SYNC = 13
# Bumped when a sync starts reading new streams; the first sync after an upgrade
# then backfills the whole window so the new streams are complete too.
SYNC_DATA_VERSION = 3
MAX_ATTEMPTS = 3
OPEN_STATUSES = ("queued", "running")


class BudgetExceededError(Exception):
    pass


def operations_used_24h(session: Session, now: datetime | None = None) -> int:
    since = (now or utcnow()) - timedelta(hours=24)
    used = session.scalar(
        select(func.coalesce(func.sum(SyncJob.operations_used), 0)).where(
            (SyncJob.finished_at >= since) | (SyncJob.status == "running")
        )
    )
    # Phase 5: reads and mutates made for change requests share the same daily budget.
    changes = session.scalar(
        select(func.coalesce(func.sum(ChangeEvent.operations), 0)).where(
            ChangeEvent.occurred_at >= since
        )
    )
    return int(used or 0) + int(changes or 0)


def ensure_budget(session: Session, needed: int) -> None:
    budget = load_settings(session).ads_daily_operation_budget
    if operations_used_24h(session) + needed > budget:
        raise BudgetExceededError


def account_today(account: GoogleAdsAccount, now: datetime) -> date:
    try:
        tz = ZoneInfo(account.time_zone or "UTC")
    except (ZoneInfoNotFoundError, ValueError):
        tz = ZoneInfo("UTC")
    return now.astimezone(tz).date()


def plan_window(session: Session, account: GoogleAdsAccount, now: datetime) -> tuple[date, date]:
    backfill = load_settings(session).sync_backfill_days
    today = account_today(account, now)
    earliest = today - timedelta(days=backfill - 1)
    last_to = session.scalar(
        select(func.max(SyncJob.date_to)).where(
            SyncJob.ads_account_id == account.id,
            SyncJob.kind == "account_sync",
            SyncJob.status == "succeeded",
            SyncJob.data_version >= SYNC_DATA_VERSION,
        )
    )
    start = (
        earliest
        if last_to is None
        else max(earliest, last_to - timedelta(days=CONVERSION_LAG_DAYS))
    )
    return start, today


def pick_access_path(account: GoogleAdsAccount) -> AccountAccess | None:
    """Prefer direct access, then any manager path, through an active connection."""
    paths = [p for p in account.access if p.connection.status == "active"]
    paths.sort(key=lambda p: (p.login_customer_id is not None, p.login_customer_id or ""))
    return paths[0] if paths else None


def load_ads_credentials(
    session: Session, store: SecretStore | None, service_name: str, conn: GoogleConnection
) -> AdsCredentials | None:
    """Developer token, OAuth client and the connection's refresh token from the vault."""
    if store is None:
        return None
    creds = CredentialService(session, store, service_name)
    dev = creds.read_for_internal_use(CredentialKind.GOOGLE_ADS_DEVELOPER_TOKEN)
    cid = creds.read_for_internal_use(CredentialKind.GOOGLE_OAUTH_CLIENT_ID)
    secret = creds.read_for_internal_use(CredentialKind.GOOGLE_OAUTH_CLIENT_SECRET)
    ref = SecretRefRepository(session).get("google_refresh_token", f"connection:{conn.id}")
    refresh = store.get(ref.vault_service, ref.vault_username) if ref else None
    if not (dev and cid and secret and refresh):
        return None
    return AdsCredentials(dev, cid, secret, refresh)


@dataclass(frozen=True, slots=True)
class EnqueueResult:
    queued: list[str]
    skipped_open: int
    skipped_no_access: int


class SyncService:
    def __init__(self, session: Session, worker: SyncWorker) -> None:
        self.session = session
        self.worker = worker

    def _syncable_accounts(self) -> list[GoogleAdsAccount]:
        return [
            a
            for a in self.session.scalars(
                select(GoogleAdsAccount).where(GoogleAdsAccount.is_manager.is_(False))
            )
            if a.access
        ]

    def enqueue(self, account_ids: list[str] | None = None) -> EnqueueResult:
        if account_ids is None:
            accounts = self._syncable_accounts()
        else:
            accounts = []
            for aid in account_ids:
                acc = self.session.get(GoogleAdsAccount, aid)
                if acc is None:
                    raise NotFoundError("Reklam hesabı bulunamadı.", code="account_not_found")
                if acc.is_manager:
                    raise ConflictError(
                        "MCC hesaplarında kampanya verisi yoktur; alt hesapları senkronize edin.",
                        code="manager_account",
                    )
                accounts.append(acc)
        open_ids = set(
            self.session.scalars(
                select(SyncJob.ads_account_id).where(SyncJob.status.in_(OPEN_STATUSES))
            )
        )
        queued: list[str] = []
        skipped_open = skipped_no_access = 0
        for acc in accounts:
            if acc.id in open_ids:
                skipped_open += 1
                continue
            if pick_access_path(acc) is None:
                skipped_no_access += 1
                continue
            job = SyncJob(kind="account_sync", ads_account_id=acc.id)
            self.session.add(job)
            self.session.flush()
            queued.append(job.id)
        if queued:
            AuditLogRepository(self.session).record(
                "sync.enqueued", entity_type="sync", details={"jobs": len(queued)}
            )
        # Jobs must be visible to worker threads before they start.
        self.session.commit()
        for job_id in queued:
            self.worker.submit(job_id)
        return EnqueueResult(queued, skipped_open, skipped_no_access)

    def recent_jobs(self, limit: int = 50) -> list[SyncJob]:
        return list(
            self.session.scalars(select(SyncJob).order_by(SyncJob.queued_at.desc()).limit(limit))
        )


class SyncWorker:
    """Runs sync jobs on a small thread pool (or inline, for tests)."""

    def __init__(
        self,
        session_factory: Callable[[], Session],
        store: SecretStore | None,
        service_name: str,
        runtime: GoogleRuntime,
        *,
        max_workers: int = 3,
        inline: bool = False,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._session_factory = session_factory
        self._store = store
        self._service_name = service_name
        self._runtime = runtime
        self._inline = inline
        self._sleep = sleep
        self._executor = (
            None
            if inline
            else ThreadPoolExecutor(max_workers=max_workers, thread_name_prefix="sync")
        )
        self._budget_lock = threading.Lock()

    def submit(self, job_id: str) -> None:
        if self._executor is None:
            self.run(job_id)
        else:
            self._executor.submit(self.run, job_id)

    def shutdown(self) -> None:
        if self._executor is not None:
            self._executor.shutdown(wait=False, cancel_futures=True)

    @staticmethod
    def mark_interrupted(session_factory: Callable[[], Session]) -> int:
        """Jobs left open by a previous process can never finish: close them."""
        session = session_factory()
        try:
            jobs = list(session.scalars(select(SyncJob).where(SyncJob.status.in_(OPEN_STATUSES))))
            for job in jobs:
                job.status = "failed"
                job.error_code = "interrupted"
                job.finished_at = utcnow()
            session.commit()
            return len(jobs)
        finally:
            session.close()

    # ------------------------------------------------------------------
    def run(self, job_id: str) -> None:
        session = self._session_factory()
        try:
            self._run(session, job_id)
        except Exception as exc:
            session.rollback()
            log.error("sync.job_crashed", job_id=job_id, error_type=type(exc).__name__)
            job = session.get(SyncJob, job_id)
            if job is not None and job.status in OPEN_STATUSES:
                job.status, job.error_code, job.finished_at = "failed", "internal_error", utcnow()
                session.commit()
        finally:
            session.close()

    def _fail(self, session: Session, job: SyncJob, code: str) -> None:
        job.status, job.error_code, job.finished_at = "failed", code[:120], utcnow()
        session.commit()
        log.info("sync.job_failed", job_id=job.id, error=code)

    def _credentials(self, session: Session, conn: GoogleConnection) -> AdsCredentials | None:
        return load_ads_credentials(session, self._store, self._service_name, conn)

    def _invalid_clicks(
        self,
        gateway: AdsGateway,
        job: SyncJob,
        customer_id: str,
        login: str | None,
        window: tuple[date, date],
    ) -> list[InvalidClickDayRow] | None:
        """Optional stream: a rejected query marks it unavailable, the sync goes on."""
        for attempt in range(1, MAX_ATTEMPTS + 1):
            try:
                rows = gateway.invalid_click_daily_metrics(customer_id, login, *window)
            except AdsError as exc:
                if exc.retryable and attempt < MAX_ATTEMPTS:
                    self._sleep(2 ** (attempt - 1) + random.random())  # noqa: S311  # nosec B311
                    continue
                job.invalid_clicks_status, job.invalid_clicks_error = "unavailable", exc.code
                log.warning("sync.invalid_clicks_unavailable", job_id=job.id, code=exc.code)
                return None
            job.invalid_clicks_status, job.invalid_clicks_error = "ok", None
            return rows
        return None  # pragma: no cover - the loop always returns

    def _run(self, session: Session, job_id: str) -> None:
        job = session.get(SyncJob, job_id)
        if job is None or job.status != "queued" or job.ads_account_id is None:
            return
        account = session.get(GoogleAdsAccount, job.ads_account_id)
        if account is None:
            return self._fail(session, job, "account_not_found")
        path = pick_access_path(account)
        if path is None:
            return self._fail(session, job, "no_active_access")
        creds = self._credentials(session, path.connection)
        if creds is None:
            return self._fail(session, job, "credentials_missing")

        now = utcnow()
        job.date_from, job.date_to = plan_window(session, account, now)
        job.connection_id = path.connection_id
        with self._budget_lock:  # budget check + start must be atomic across workers
            try:
                ensure_budget(session, OPS_PER_ACCOUNT_SYNC)
            except BudgetExceededError:
                return self._fail(session, job, "operation_budget_exceeded")
            job.status, job.started_at = "running", now
            # Reserve the operations so parallel jobs see them.
            job.operations_used = OPS_PER_ACCOUNT_SYNC
            session.commit()

        gateway = self._runtime.gateway_factory(creds)
        login = path.login_customer_id
        error: AdsError | None = None
        for attempt in range(1, MAX_ATTEMPTS + 1):
            job.attempts = attempt
            try:
                cust, d1, d2 = account.customer_id, job.date_from, job.date_to
                campaigns = gateway.list_campaigns(cust, login)
                days = gateway.campaign_daily_metrics(cust, login, d1, d2)
                ad_groups = gateway.list_ad_groups(cust, login)
                keywords = gateway.list_keywords(cust, login)
                keyword_days = gateway.keyword_daily_metrics(cust, login, d1, d2)
                term_days = gateway.search_term_daily_metrics(cust, login, d1, d2)
                ads = gateway.list_ads(cust, login)
                ad_days = gateway.ad_daily_metrics(cust, login, d1, d2)
                conversion_actions = gateway.list_conversion_actions(cust, login)
                segment_days = gateway.segment_daily_metrics(cust, login, d1, d2)
                location_days = gateway.location_daily_metrics(cust, login, d1, d2)
                error = None
                break
            except AdsError as exc:
                error = exc
                if not exc.retryable or attempt == MAX_ATTEMPTS:
                    break
                self._sleep(2 ** (attempt - 1) + random.random())  # noqa: S311  # nosec B311 (jitter)
        job.operations_used = gateway.operations_used
        if error is not None:
            if error.needs_reauth:
                conn = session.get(GoogleConnection, path.connection_id)
                if conn is not None:
                    conn.status, conn.last_error_code = "needs_reauth", error.code
            return self._fail(session, job, f"ads:{error.code}")
        invalid_days = self._invalid_clicks(
            gateway, job, account.customer_id, login, (job.date_from, job.date_to)
        )
        job.operations_used = gateway.operations_used

        existing = {
            c.campaign_id: c
            for c in session.scalars(select(Campaign).where(Campaign.ads_account_id == account.id))
        }
        for row in campaigns:
            c = existing.get(row.campaign_id)
            if c is None:
                c = Campaign(ads_account_id=account.id, campaign_id=row.campaign_id)
                session.add(c)
            c.name = row.name
            c.status = row.status
            c.primary_status = row.primary_status
            c.channel_type = row.channel_type
            c.bidding_strategy_type = row.bidding_strategy_type
            c.budget_amount_micros = row.budget_amount_micros
            c.start_date_time = row.start_date_time
            c.end_date_time = row.end_date_time
            c.target_google_search = row.target_google_search
            c.target_search_network = row.target_search_network
            c.target_content_network = row.target_content_network
            c.positive_geo_target_type = row.positive_geo_target_type
            c.synced_at = now
        account.auto_tagging_enabled = next(
            (r.auto_tagging_enabled for r in campaigns if r.auto_tagging_enabled is not None), None
        )
        session.execute(
            delete(CampaignDailyMetric).where(
                CampaignDailyMetric.ads_account_id == account.id,
                CampaignDailyMetric.date >= job.date_from,
                CampaignDailyMetric.date <= job.date_to,
            )
        )
        for d in days:
            session.add(
                CampaignDailyMetric(
                    ads_account_id=account.id,
                    campaign_id=d.campaign_id,
                    date=d.date,
                    impressions=d.impressions,
                    clicks=d.clicks,
                    cost_micros=d.cost_micros,
                    conversions=d.conversions,
                    conversions_value_micros=_micros(d.conversions_value),
                    all_conversions=d.all_conversions,
                    search_impression_share=d.search_impression_share,
                    search_budget_lost_is=d.search_budget_lost_impression_share,
                    search_rank_lost_is=d.search_rank_lost_impression_share,
                )
            )
        _replace_entities(session, account.id, ad_groups, keywords, now)
        _replace_ads(session, account.id, ads, conversion_actions, now)
        _replace_window(
            session, account.id, job.date_from, job.date_to, keyword_days, term_days, ad_days
        )
        _replace_segments(
            session, account.id, job.date_from, job.date_to, segment_days, location_days
        )
        if invalid_days is not None:
            _replace_invalid_clicks(session, account.id, job.date_from, job.date_to, invalid_days)
        account.last_synced_at = utcnow()
        job.data_version = SYNC_DATA_VERSION
        job.status, job.finished_at = "succeeded", utcnow()
        job.rows_written = (
            len(campaigns)
            + len(days)
            + len(ad_groups)
            + len(keywords)
            + len(keyword_days)
            + len(term_days)
            + len(ads)
            + len(ad_days)
            + len(conversion_actions)
            + len(segment_days)
            + len(location_days)
            + len(invalid_days or [])
        )
        session.commit()
        log.info(
            "sync.job_succeeded",
            job_id=job.id,
            campaigns=len(campaigns),
            days=len(days),
            keywords=len(keywords),
            search_term_rows=len(term_days),
            ads=len(ads),
            conversion_actions=len(conversion_actions),
            ops=job.operations_used,
        )
        return None


def _micros(value: float) -> int:
    return round(value * 1_000_000)


def _replace_entities(
    session: Session,
    account_id: str,
    ad_groups: list[AdGroupRow],
    keywords: list[KeywordRow],
    now: datetime,
) -> None:
    """Ad groups and keywords are snapshots: rows not returned any more are gone."""
    session.execute(delete(AdGroup).where(AdGroup.ads_account_id == account_id))
    session.execute(delete(Keyword).where(Keyword.ads_account_id == account_id))
    for g in ad_groups:
        session.add(
            AdGroup(
                ads_account_id=account_id,
                ad_group_id=g.ad_group_id,
                campaign_id=g.campaign_id,
                name=g.name,
                status=g.status,
                synced_at=now,
            )
        )
    for k in keywords:
        session.add(
            Keyword(
                ads_account_id=account_id,
                ad_group_id=k.ad_group_id,
                criterion_id=k.criterion_id,
                campaign_id=k.campaign_id,
                text=k.text,
                match_type=k.match_type,
                status=k.status,
                quality_score=k.quality_score,
                synced_at=now,
            )
        )


def _replace_ads(
    session: Session,
    account_id: str,
    ads: list[AdRow],
    conversion_actions: list[ConversionActionRow],
    now: datetime,
) -> None:
    """Ads and conversion actions are snapshots too."""
    session.execute(delete(Ad).where(Ad.ads_account_id == account_id))
    session.execute(delete(ConversionAction).where(ConversionAction.ads_account_id == account_id))
    for a in ads:
        session.add(
            Ad(
                ads_account_id=account_id,
                ad_group_id=a.ad_group_id,
                ad_id=a.ad_id,
                campaign_id=a.campaign_id,
                type=a.type,
                status=a.status,
                ad_strength=a.ad_strength,
                approval_status=a.approval_status,
                review_status=a.review_status,
                policy_topics=list(a.policy_topics),
                final_urls=list(a.final_urls),
                headlines=list(a.headlines),
                descriptions=list(a.descriptions),
                path1=a.path1,
                path2=a.path2,
                synced_at=now,
            )
        )
    for c in conversion_actions:
        session.add(
            ConversionAction(
                ads_account_id=account_id,
                conversion_action_id=c.conversion_action_id,
                name=c.name,
                status=c.status,
                type=c.type,
                category=c.category,
                origin=c.origin,
                primary_for_goal=c.primary_for_goal,
                include_in_conversions_metric=c.include_in_conversions_metric,
                counting_type=c.counting_type,
                default_value_micros=None if c.default_value is None else _micros(c.default_value),
                default_currency_code=c.default_currency_code,
                always_use_default_value=c.always_use_default_value,
                click_through_lookback_days=c.click_through_lookback_days,
                view_through_lookback_days=c.view_through_lookback_days,
                synced_at=now,
            )
        )


def _replace_window(
    session: Session,
    account_id: str,
    d1: date,
    d2: date,
    keyword_days: list[KeywordDayRow],
    term_days: list[SearchTermDayRow],
    ad_days: list[AdDayRow],
) -> None:
    for model in (KeywordDailyMetric, SearchTermDailyMetric, AdDailyMetric):
        session.execute(
            delete(model).where(
                model.ads_account_id == account_id, model.date >= d1, model.date <= d2
            )
        )
    for kd in keyword_days:
        m = kd.metrics
        session.add(
            KeywordDailyMetric(
                ads_account_id=account_id,
                ad_group_id=kd.ad_group_id,
                criterion_id=kd.criterion_id,
                date=kd.date,
                impressions=m.impressions,
                clicks=m.clicks,
                cost_micros=m.cost_micros,
                conversions=m.conversions,
                conversions_value_micros=_micros(m.conversions_value),
            )
        )
    for ad in ad_days:
        m = ad.metrics
        session.add(
            AdDailyMetric(
                ads_account_id=account_id,
                ad_group_id=ad.ad_group_id,
                ad_id=ad.ad_id,
                date=ad.date,
                impressions=m.impressions,
                clicks=m.clicks,
                cost_micros=m.cost_micros,
                conversions=m.conversions,
                conversions_value_micros=_micros(m.conversions_value),
            )
        )
    # Google may return the same term twice for one day/ad group (e.g. different
    # match sources); sum them so the primary key holds.
    merged: dict[tuple[str, str, str, date], SearchTermDailyMetric] = {}
    for td in term_days:
        key = (td.campaign_id, td.ad_group_id, td.search_term[:500], td.date)
        row = merged.get(key)
        m = td.metrics
        if row is None:
            merged[key] = SearchTermDailyMetric(
                ads_account_id=account_id,
                campaign_id=td.campaign_id,
                ad_group_id=td.ad_group_id,
                search_term=td.search_term[:500],
                date=td.date,
                status=td.status,
                impressions=m.impressions,
                clicks=m.clicks,
                cost_micros=m.cost_micros,
                conversions=m.conversions,
                conversions_value_micros=_micros(m.conversions_value),
            )
        else:
            row.impressions += m.impressions
            row.clicks += m.clicks
            row.cost_micros += m.cost_micros
            row.conversions += m.conversions
            row.conversions_value_micros += _micros(m.conversions_value)
    session.add_all(merged.values())


def _add_metrics(row: SegmentDailyMetric | LocationDailyMetric, m: MetricValues) -> None:
    row.impressions += m.impressions
    row.clicks += m.clicks
    row.cost_micros += m.cost_micros
    row.conversions += m.conversions
    row.conversions_value_micros += _micros(m.conversions_value)


def _replace_segments(
    session: Session,
    account_id: str,
    d1: date,
    d2: date,
    segment_days: list[SegmentDayRow],
    location_days: list[LocationDayRow],
) -> None:
    """Hour/device rows come per campaign and are summed to the account; location
    rows are summed in case the API splits a key across rows."""
    for model in (SegmentDailyMetric, LocationDailyMetric):
        session.execute(
            delete(model).where(
                model.ads_account_id == account_id, model.date >= d1, model.date <= d2
            )
        )
    segs: dict[tuple[date, int, str], SegmentDailyMetric] = {}
    for sd in segment_days:
        key = (sd.date, sd.hour, sd.device)
        if key not in segs:
            segs[key] = SegmentDailyMetric(
                ads_account_id=account_id,
                date=sd.date,
                hour=sd.hour,
                device=sd.device,
                impressions=0,
                clicks=0,
                cost_micros=0,
                conversions=0.0,
                conversions_value_micros=0,
            )
        _add_metrics(segs[key], sd.metrics)
    locs: dict[tuple[str, date, str, str], LocationDailyMetric] = {}
    for ld in location_days:
        lkey = (ld.view, ld.date, ld.country_criterion_id, ld.dimension)
        if lkey not in locs:
            locs[lkey] = LocationDailyMetric(
                ads_account_id=account_id,
                view=ld.view,
                date=ld.date,
                country_criterion_id=ld.country_criterion_id,
                dimension=ld.dimension,
                impressions=0,
                clicks=0,
                cost_micros=0,
                conversions=0.0,
                conversions_value_micros=0,
            )
        _add_metrics(locs[lkey], ld.metrics)
    session.add_all(segs.values())
    session.add_all(locs.values())


def _replace_invalid_clicks(
    session: Session, account_id: str, d1: date, d2: date, rows: list[InvalidClickDayRow]
) -> None:
    session.execute(
        delete(InvalidClickDailyMetric).where(
            InvalidClickDailyMetric.ads_account_id == account_id,
            InvalidClickDailyMetric.date >= d1,
            InvalidClickDailyMetric.date <= d2,
        )
    )
    merged: dict[tuple[str, date], InvalidClickDailyMetric] = {}
    for r in rows:
        key = (r.campaign_id, r.date)
        row = merged.get(key)
        if row is None:
            row = merged[key] = InvalidClickDailyMetric(
                ads_account_id=account_id,
                campaign_id=r.campaign_id,
                date=r.date,
                clicks=0,
                invalid_clicks=0,
            )
            session.add(row)
        row.clicks += r.clicks
        row.invalid_clicks += r.invalid_clicks


def record_discovery_job(
    session: Session, connection_id: str, gateway: AdsGateway, error_code: str | None
) -> None:
    now = utcnow()
    session.add(
        SyncJob(
            kind="discovery",
            connection_id=connection_id,
            status="failed" if error_code else "succeeded",
            started_at=now,
            finished_at=now,
            attempts=1,
            operations_used=gateway.operations_used,
            error_code=error_code,
        )
    )
