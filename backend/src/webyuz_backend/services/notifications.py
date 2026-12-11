"""Notification center: alerts derived from current state, with stored read state.

Nothing is generated from timers or events, so an alert disappears as soon as
its cause is fixed (e.g. the connection is re-authorized, the next sync
succeeds). Each alert has a stable dedup key; a new failure gets a new key
(job id), so it is shown again even if an older one was read.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Literal

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from webyuz_backend.db.base import utcnow
from webyuz_backend.db.models import (
    AuditLogEntry,
    GoogleAdsAccount,
    GoogleConnection,
    NotificationState,
    SyncJob,
)
from webyuz_backend.services.settings import load_settings
from webyuz_backend.services.sync import operations_used_24h

Severity = Literal["info", "warning", "danger"]
BUDGET_WARN_RATIO = 0.9
READ_STATE_RETENTION_DAYS = 30
RECOVERY_ALERT_DAYS = 30
RECOVERY_KINDS = {"corrupt_restored", "corrupt_reset", "migration_rolled_back"}
AUTOPILOT_APPLIED_DAYS = 7
AUTOPILOT_STOPPED_DAYS = 30


@dataclass(slots=True)
class Notification:
    key: str
    kind: str
    severity: Severity
    params: dict[str, str | int] = field(default_factory=dict)
    entity_type: str | None = None
    entity_id: str | None = None
    since: datetime | None = None
    read: bool = False


def _derive(session: Session, now: datetime) -> list[Notification]:
    out: list[Notification] = []
    for c in session.scalars(select(GoogleConnection)):
        if c.status == "needs_reauth":
            out.append(
                Notification(
                    f"needs_reauth:{c.id}",
                    "needs_reauth",
                    "danger",
                    {"email": c.email},
                    "google_connection",
                    c.id,
                    c.updated_at,
                )
            )
        elif c.status == "error":
            out.append(
                Notification(
                    f"connection_error:{c.id}:{c.last_error_code or ''}",
                    "connection_error",
                    "warning",
                    {"email": c.email, "code": c.last_error_code or "?"},
                    "google_connection",
                    c.id,
                    c.updated_at,
                )
            )

    # The latest account sync of each account; alert only if it failed.
    latest = (
        select(SyncJob.ads_account_id, func.max(SyncJob.queued_at).label("q"))
        .where(SyncJob.kind == "account_sync")
        .group_by(SyncJob.ads_account_id)
        .subquery()
    )
    failed = session.execute(
        select(SyncJob, GoogleAdsAccount)
        .join(
            latest,
            (SyncJob.ads_account_id == latest.c.ads_account_id) & (SyncJob.queued_at == latest.c.q),
        )
        .join(GoogleAdsAccount, GoogleAdsAccount.id == SyncJob.ads_account_id)
        .where(SyncJob.status == "failed")
    ).all()
    for job, acc in failed:
        out.append(
            Notification(
                f"sync_failed:{acc.id}:{job.id}",
                "sync_failed",
                "warning",
                {"account": acc.descriptive_name or acc.customer_id, "code": job.error_code or "?"},
                "ads_account",
                acc.id,
                job.finished_at,
            )
        )

    # Startup recovery (damaged database, rolled back migration): shown for 30 days.
    for e in session.scalars(
        select(AuditLogEntry).where(
            AuditLogEntry.action == "db.recovered",
            AuditLogEntry.occurred_at >= now - timedelta(days=RECOVERY_ALERT_DAYS),
        )
    ):
        kind = str(e.details.get("kind") or "unknown")
        out.append(
            Notification(
                f"db_recovered:{e.id}",
                f"db_{kind}" if kind in RECOVERY_KINDS else "db_recovered",
                "danger" if kind == "corrupt_reset" else "warning",
                {
                    "kind": kind,
                    "backup": str(e.details.get("restored_from") or "—"),
                    "file": str(e.details.get("quarantined") or "—"),
                },
                None,
                None,
                e.occurred_at,
            )
        )

    # Autopilot (ADR-029): what it changed (7 days) and where it stopped itself.
    settings = load_settings(session)
    names = {
        a.id: a.descriptive_name or a.customer_id for a in session.scalars(select(GoogleAdsAccount))
    }
    for e in session.scalars(
        select(AuditLogEntry).where(
            AuditLogEntry.action == "autopilot.applied",
            AuditLogEntry.occurred_at >= now - timedelta(days=AUTOPILOT_APPLIED_DAYS),
        )
    ):
        account = e.entity_id or ""
        out.append(
            Notification(
                f"autopilot_applied:{e.id}",
                "autopilot_applied",
                "info",
                {"account": names.get(account, "?"), "count": int(e.details.get("count") or 0)},
                "ads_account",
                account,
                e.occurred_at,
            )
        )
    for e in session.scalars(
        select(AuditLogEntry).where(
            AuditLogEntry.action == "autopilot.stopped",
            AuditLogEntry.occurred_at >= now - timedelta(days=AUTOPILOT_STOPPED_DAYS),
        )
    ):
        account = e.entity_id or ""
        if account in settings.autopilot_account_ids:  # re-enabled by the user
            continue
        out.append(
            Notification(
                f"autopilot_stopped:{e.id}",
                "autopilot_stopped",
                "warning",
                {"account": names.get(account, "?"), "code": str(e.details.get("code") or "?")},
                "ads_account",
                account,
                e.occurred_at,
            )
        )

    budget = settings.ads_daily_operation_budget
    used = operations_used_24h(session, now)
    if used >= budget * BUDGET_WARN_RATIO:
        out.append(
            Notification(
                f"budget:{now.date().isoformat()}",
                "budget_high",
                "danger" if used >= budget else "warning",
                {"used": used, "budget": budget},
                None,
                None,
                now,
            )
        )
    return out


def list_notifications(session: Session, now: datetime | None = None) -> list[Notification]:
    now = now or utcnow()
    items = _derive(session, now)
    read = set(session.scalars(select(NotificationState.dedup_key)))
    for n in items:
        n.read = n.key in read
    order = {"danger": 0, "warning": 1, "info": 2}
    items.sort(key=lambda n: (n.read, order[n.severity], n.key))
    # Forget read state of alerts that are long gone.
    active = {n.key for n in items}
    cutoff = now - timedelta(days=READ_STATE_RETENTION_DAYS)
    stale = [
        k
        for k, at in session.execute(
            select(NotificationState.dedup_key, NotificationState.read_at).where(
                NotificationState.read_at < cutoff
            )
        ).all()
        if k not in active
    ]
    if stale:
        session.execute(delete(NotificationState).where(NotificationState.dedup_key.in_(stale)))
        session.commit()
    return items


def mark_read(session: Session, keys: list[str] | None) -> int:
    """Mark the given (or all current) alerts as read; returns how many were new."""
    current = {n.key for n in _derive(session, utcnow())}
    wanted = current if keys is None else current & set(keys)
    already = set(session.scalars(select(NotificationState.dedup_key)))
    new = wanted - already
    for k in new:
        session.add(NotificationState(dedup_key=k))
    session.commit()
    return len(new)
