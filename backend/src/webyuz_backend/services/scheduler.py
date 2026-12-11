"""Background (scheduled) sync: enqueues accounts that are due, within the API budget.

Off by default (``auto_sync_enabled``). An account is due when no sync job for
it, successful or not, was queued within ``auto_sync_interval_hours``; so a
failing account is retried once per interval, not on every tick. The scheduler
never enqueues more accounts than the rolling 24 h operation budget can still
pay for, so it cannot fill the job list with budget failures.
"""

from __future__ import annotations

import threading
from collections.abc import Callable
from datetime import datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from webyuz_backend.db.base import utcnow
from webyuz_backend.db.models import GoogleAdsAccount, SyncJob
from webyuz_backend.logging_setup import get_logger
from webyuz_backend.services.settings import load_settings
from webyuz_backend.services.sync import (
    OPEN_STATUSES,
    OPS_PER_ACCOUNT_SYNC,
    SyncService,
    SyncWorker,
    operations_used_24h,
    pick_access_path,
)

log = get_logger("webyuz.scheduler")

POLL_SECONDS = 300
FIRST_TICK_SECONDS = 60


def run_each(*steps: Callable[[], object]) -> Callable[[], None]:
    """One after-tick callback that runs every step; a failing step does not stop the rest."""

    def _run() -> None:
        for step in steps:
            try:
                step()
            except Exception:
                log.exception("scheduler.step_failed")

    return _run


class AutoSyncScheduler:
    def __init__(
        self,
        session_factory: Callable[[], Session],
        worker: SyncWorker,
        *,
        poll_seconds: float = POLL_SECONDS,
        first_tick_seconds: float = FIRST_TICK_SECONDS,
        after_tick: Callable[[], object] | None = None,
    ) -> None:
        self._session_factory = session_factory
        # Runs after every tick (the autopilot, ADR-029); its errors are contained too.
        self._after_tick = after_tick
        self._worker = worker
        self._poll = poll_seconds
        self._first = first_tick_seconds
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def tick(self, now: datetime | None = None) -> list[str]:
        """Enqueue due accounts; returns the queued job ids."""
        now = now or utcnow()
        with self._session_factory() as session:
            settings = load_settings(session)
            if not settings.auto_sync_enabled:
                return []
            cutoff = now - timedelta(hours=settings.auto_sync_interval_hours)
            recent = set(
                session.scalars(
                    select(SyncJob.ads_account_id).where(
                        SyncJob.kind == "account_sync", SyncJob.queued_at >= cutoff
                    )
                )
            )
            open_jobs = int(
                session.scalar(
                    select(func.count()).select_from(SyncJob).where(SyncJob.status == "queued")
                )
                or 0
            )
            remaining = (
                settings.ads_daily_operation_budget
                - operations_used_24h(session, now)
                - open_jobs * OPS_PER_ACCOUNT_SYNC
            )
            capacity = max(0, remaining // OPS_PER_ACCOUNT_SYNC)
            busy = set(
                session.scalars(
                    select(SyncJob.ads_account_id).where(SyncJob.status.in_(OPEN_STATUSES))
                )
            )
            due = [
                a
                for a in session.scalars(
                    select(GoogleAdsAccount).where(GoogleAdsAccount.is_manager.is_(False))
                )
                if a.id not in recent and a.id not in busy and pick_access_path(a) is not None
            ]
            if not due:
                return []
            # Never-synced first, then the stalest.
            due.sort(key=lambda a: (a.last_synced_at is not None, a.last_synced_at or now))
            if capacity < len(due):
                log.info("scheduler.budget_limited", due=len(due), capacity=capacity)
            chosen = [a.id for a in due[:capacity]]
            if not chosen:
                return []
            result = SyncService(session, self._worker).enqueue(chosen)
            log.info("scheduler.enqueued", jobs=len(result.queued))
            return result.queued

    def _loop(self) -> None:
        wait = self._first
        while not self._stop.wait(wait):
            wait = self._poll
            try:
                self.tick()
            except Exception:  # a bad tick must not kill the scheduler
                log.exception("scheduler.tick_failed")
            if self._after_tick is not None:
                try:
                    self._after_tick()
                except Exception:
                    log.exception("scheduler.after_tick_failed")

    def start(self) -> None:
        if self._thread is None:
            self._thread = threading.Thread(target=self._loop, name="auto-sync", daemon=True)
            self._thread.start()

    def stop(self) -> None:
        self._stop.set()
