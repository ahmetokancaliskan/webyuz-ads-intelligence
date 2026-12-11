"""Live API diagnostics (ADR-032): run every read the app depends on once, on a
real account the user picks, and report which ones the API accepted.

Google Ads: the same gateway methods the sync uses, each called once for one
day (yesterday in the account's time zone), no retries. The operations count
toward the daily budget through a ``sync_jobs`` row of kind ``diagnostic``
that is not tied to the account (so it never looks like a failed sync).
Nothing is stored except that row and an audit log entry; no data is written
to the account tables. Meta: token check, account list, campaigns and one day
of account- and campaign-level insights.

The text summary is meant to be pasted into a support conversation: it holds
API names, result codes and row counts only (no names, no tokens, customer IDs
masked to their last four digits).
"""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy.orm import Session

from webyuz_backend.db.base import utcnow
from webyuz_backend.db.models import GoogleAdsAccount, SyncJob
from webyuz_backend.integrations.google_ads import API_VERSION as GOOGLE_API_VERSION
from webyuz_backend.integrations.google_ads.gateway import AdsError, AdsGateway
from webyuz_backend.integrations.google_auth.runtime import GoogleRuntime
from webyuz_backend.integrations.meta_ads.client import API_VERSION as META_API_VERSION
from webyuz_backend.integrations.meta_ads.gateway import MetaApiError
from webyuz_backend.repositories.audit import AuditLogRepository
from webyuz_backend.security.redaction import redact_text
from webyuz_backend.services.errors import ConflictError, NotFoundError, ServiceError
from webyuz_backend.services.meta_ads import GatewayFactory, MetaAdsService, account_today
from webyuz_backend.services.sync import (
    BudgetExceededError,
    ensure_budget,
    load_ads_credentials,
    pick_access_path,
)
from webyuz_backend.services.sync import account_today as google_account_today
from webyuz_backend.vault.store import SecretStore

GOOGLE_OPS = 13  # one per check below (location uses two)


@dataclass(slots=True)
class Check:
    name: str
    status: str  # ok | error | skipped
    rows: int | None = None
    code: str | None = None
    detail: str | None = None
    ms: int = 0


@dataclass(slots=True)
class DiagnosticReport:
    source: str
    api_version: str
    account_ref: str
    day: str
    started_at: datetime
    checks: list[Check] = field(default_factory=list)
    operations_used: int = 0

    @property
    def ok(self) -> int:
        return sum(1 for c in self.checks if c.status == "ok")

    @property
    def failed(self) -> int:
        return sum(1 for c in self.checks if c.status == "error")

    def text(self, app_version: str) -> str:
        lines = [
            f"WebYüz Ads Intelligence {app_version} · tanılama",
            f"{self.source} {self.api_version} · hesap {self.account_ref} · gün {self.day}",
            f"{self.started_at.strftime('%Y-%m-%d %H:%M UTC')} · "
            f"{self.ok} başarılı, {self.failed} hatalı"
            + (f" · {self.operations_used} işlem" if self.source == "google_ads" else ""),
        ]
        for c in self.checks:
            if c.status == "ok":
                lines.append(f"[OK]   {c.name}: {c.rows} satır ({c.ms} ms)")
            elif c.status == "skipped":
                lines.append(f"[--]   {c.name}: atlandı")
            else:
                extra = f" — {c.detail}" if c.detail else ""
                lines.append(f"[HATA] {c.name}: {c.code}{extra}")
        return "\n".join(lines)


def mask(identifier: str) -> str:
    digits = "".join(ch for ch in identifier if ch.isdigit())
    return f"…{digits[-4:]}" if len(digits) >= 4 else "…"


def _timed(name: str, fn: Callable[[], Any]) -> tuple[Check, Exception | None]:
    start = time.perf_counter()
    try:
        result = fn()
    except (AdsError, MetaApiError) as exc:
        ms = int((time.perf_counter() - start) * 1000)
        detail = getattr(exc, "detail", None)
        return Check(name, "error", code=exc.code[:120], detail=detail, ms=ms), exc
    ms = int((time.perf_counter() - start) * 1000)
    rows = len(result) if isinstance(result, list | tuple) else 1
    return Check(name, "ok", rows=rows, ms=ms), None


def run_google(
    session: Session,
    store: SecretStore | None,
    service_name: str,
    runtime: GoogleRuntime,
    account_id: str,
    now: datetime | None = None,
) -> DiagnosticReport:
    now = now or utcnow()
    account = session.get(GoogleAdsAccount, account_id)
    if account is None:
        raise NotFoundError("Hesap bulunamadı.", code="account_not_found")
    if account.is_manager:
        raise ServiceError("Yönetici (MCC) hesabı tanılanmaz.", code="manager_account")
    path = pick_access_path(account)
    if path is None:
        raise ConflictError("Hesaba etkin bir Google bağlantısı yok.", code="no_active_access")
    creds = load_ads_credentials(session, store, service_name, path.connection)
    if creds is None:
        raise ConflictError("Google API bilgileri eksik.", code="credentials_missing")
    try:
        ensure_budget(session, GOOGLE_OPS)
    except BudgetExceededError:
        raise ConflictError(
            "Günlük API işlem bütçesi bu kontrol için yetmiyor.", code="operation_budget_exceeded"
        ) from None

    day = google_account_today(account, now) - timedelta(days=1)
    job = SyncJob(
        kind="diagnostic",
        connection_id=path.connection_id,
        status="running",
        date_from=day,
        date_to=day,
        started_at=now,
        attempts=1,
        operations_used=GOOGLE_OPS,  # reserved until the real count is known
    )
    session.add(job)
    session.commit()

    gateway: AdsGateway = runtime.gateway_factory(creds)
    cust, login = account.customer_id, path.login_customer_id
    report = DiagnosticReport("google_ads", GOOGLE_API_VERSION, mask(cust), day.isoformat(), now)
    steps: list[tuple[str, Callable[[], Any]]] = [
        ("campaign", lambda: gateway.list_campaigns(cust, login)),
        ("campaign_metrics", lambda: gateway.campaign_daily_metrics(cust, login, day, day)),
        ("ad_group", lambda: gateway.list_ad_groups(cust, login)),
        ("keyword", lambda: gateway.list_keywords(cust, login)),
        ("keyword_metrics", lambda: gateway.keyword_daily_metrics(cust, login, day, day)),
        ("search_term_metrics", lambda: gateway.search_term_daily_metrics(cust, login, day, day)),
        ("ad", lambda: gateway.list_ads(cust, login)),
        ("ad_metrics", lambda: gateway.ad_daily_metrics(cust, login, day, day)),
        ("conversion_action", lambda: gateway.list_conversion_actions(cust, login)),
        ("device_hour_metrics", lambda: gateway.segment_daily_metrics(cust, login, day, day)),
        ("location_metrics", lambda: gateway.location_daily_metrics(cust, login, day, day)),
        ("invalid_clicks", lambda: gateway.invalid_click_daily_metrics(cust, login, day, day)),
    ]
    for name, fn in steps:
        check, exc = _timed(name, fn)
        report.checks.append(check)
        if isinstance(exc, AdsError) and (exc.needs_reauth or exc.code.startswith("authorization")):
            # The rest would fail the same way; do not spend more operations.
            for rest, _ in steps[len(report.checks) :]:
                report.checks.append(Check(rest, "skipped"))
            break
    report.operations_used = gateway.operations_used
    job.operations_used = gateway.operations_used
    job.status = "failed" if report.failed else "succeeded"
    job.error_code = next((c.code for c in report.checks if c.code), None)
    job.finished_at = utcnow()
    AuditLogRepository(session).record(
        "diagnostics.google",
        entity_type="ads_account",
        entity_id=account.id,
        details={"ok": report.ok, "failed": report.failed, "ops": report.operations_used},
    )
    return report


def run_meta(
    session: Session,
    store: SecretStore | None,
    service_name: str,
    factory: GatewayFactory,
    account_id: str | None,
    now: datetime | None = None,
) -> DiagnosticReport:
    now = now or utcnow()
    svc = MetaAdsService(session, store, service_name, factory)
    account = svc.get(account_id) if account_id else None
    gateway = svc.gateway()  # raises meta_token_missing when no token is stored
    day = account_today(account.time_zone if account else None, now) - timedelta(days=1)
    ref = mask(account.account_id) if account else "—"
    report = DiagnosticReport("meta_ads", META_API_VERSION, ref, day.isoformat(), now)
    check, exc = _timed("me", gateway.me)
    report.checks.append(check)
    names = ["ad_accounts", "campaigns", "insights_account", "insights_campaign"]
    if isinstance(exc, MetaApiError):
        report.checks += [Check(n, "skipped") for n in names]
    else:
        report.checks.append(_timed("ad_accounts", gateway.ad_accounts)[0])
        if account is None:
            report.checks += [Check(n, "skipped") for n in names[1:]]
        else:
            act = account.id
            report.checks.append(_timed("campaigns", lambda: gateway.campaigns(act))[0])
            for level in ("account", "campaign"):

                def insights(lv: str = level) -> Any:
                    return gateway.daily_insights(act, lv, day, day)

                report.checks.append(_timed(f"insights_{level}", insights)[0])
    for c in report.checks:
        if c.detail:
            c.detail = redact_text(c.detail)
    AuditLogRepository(session).record(
        "diagnostics.meta",
        entity_type="meta",
        entity_id=account.id if account else None,
        details={"ok": report.ok, "failed": report.failed},
    )
    return report
