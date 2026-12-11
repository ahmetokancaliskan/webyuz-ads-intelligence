"""Autopilot (Phase 8, ADR-029): low-risk changes applied within the user's rules.

The autopilot does exactly what a user could do by hand in Assistant mode, for
one kind of change only, and only when every condition holds:

* the operating mode is ``autopilot`` and the account is in
  ``autopilot_account_ids`` (both set by the user; empty by default);
* the change is an **exact-match campaign negative** (``risk == "low"``,
  reversible) drafted from a finding of a rule in ``autopilot_rules`` with
  confidence >= ``MIN_CONFIDENCE``; keyword pauses, budgets, bids, targeting
  and conversion goals are never touched;
* the finding comes from an audit of data synced within ``MAX_DATA_AGE``; the
  audit is run locally (no API calls) when the account was synced after the
  last audit;
* the user has not rejected or snoozed the finding, and no change for it
  exists (an undo by the user is final: the autopilot never redoes it);
* the converting-term protection of ChangeService holds, the change passes
  ``validate_only`` and the live re-check, and at most
  ``autopilot_daily_limit`` changes per account are made in any 24 h.

Any validation or apply failure stops the autopilot for that account (it is
removed from ``autopilot_account_ids``) and raises a notification. Every
change is recorded with ``origin = "autopilot"`` and can be undone from the
History page like any other.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from webyuz_backend.audit.engine import latest_run, run_audit
from webyuz_backend.db.models import (
    AuditFinding,
    ChangeEvent,
    ChangeRequest,
    FindingState,
    GoogleAdsAccount,
)
from webyuz_backend.integrations.google_auth.runtime import GoogleRuntime
from webyuz_backend.logging_setup import get_logger
from webyuz_backend.repositories.audit import AuditLogRepository
from webyuz_backend.repositories.settings import SettingsRepository
from webyuz_backend.schemas.settings import AppSettings, OperatingMode
from webyuz_backend.services.changes import OPEN, ChangeService
from webyuz_backend.services.errors import ServiceError
from webyuz_backend.services.settings import load_settings
from webyuz_backend.vault.store import SecretStore

log = get_logger("webyuz.autopilot")

MIN_CONFIDENCE = 0.75
MAX_DATA_AGE = timedelta(hours=48)
# Autopilot drafts it gave up on without touching Google (limit, busy): retried later.
RETRYABLE_PREFIX = "autopilot:"


def _aware(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


@dataclass(slots=True)
class AccountOutcome:
    account_id: str
    applied: list[str] = field(default_factory=list)
    stopped: str | None = None  # error code that stopped the autopilot here
    skipped: str | None = None  # why nothing was evaluated (stale data, ...)


def used_last_24h(session: Session, account_id: str, now: datetime) -> int:
    """Autopilot changes that reached Google (or may have) in the last 24 h."""
    return int(
        session.scalar(
            select(func.count()).where(
                ChangeRequest.ads_account_id == account_id,
                ChangeRequest.origin == "autopilot",
                ChangeRequest.approved_at.is_not(None),
                ChangeRequest.approved_at >= now - timedelta(hours=24),
            )
        )
        or 0
    )


def _handled(session: Session, account_id: str, fingerprint: str) -> bool:
    """A change for this finding exists (other than an autopilot draft it gave up on)."""
    rows = session.scalars(
        select(ChangeRequest).where(
            ChangeRequest.ads_account_id == account_id,
            ChangeRequest.finding_fingerprint == fingerprint,
        )
    )
    return any(
        not (
            r.origin == "autopilot"
            and r.status == "rejected"
            and (r.error_code or "").startswith(RETRYABLE_PREFIX)
        )
        for r in rows
    )


def _blocked_fingerprints(session: Session, account_id: str, now: datetime) -> set[str]:
    out: set[str] = set()
    for s in session.scalars(select(FindingState).where(FindingState.ads_account_id == account_id)):
        if s.status == "rejected" or (
            s.status == "snoozed" and s.snooze_until is not None and _aware(s.snooze_until) > now
        ):
            out.add(s.fingerprint)
    return out


def candidates(
    session: Session, settings: AppSettings, account: GoogleAdsAccount, now: datetime
) -> list[AuditFinding]:
    """Findings of the latest audit the autopilot may act on, biggest impact first."""
    run = latest_run(session, account.id)
    if run is None:
        return []
    blocked = _blocked_fingerprints(session, account.id, now)
    rows = session.scalars(
        select(AuditFinding).where(
            AuditFinding.run_id == run.id,
            AuditFinding.rule_id.in_(settings.autopilot_rules),
            AuditFinding.entity_type == "search_term",
            AuditFinding.confidence >= MIN_CONFIDENCE,
        )
    ).all()
    out = [
        f
        for f in rows
        if f.fingerprint not in blocked and not _handled(session, account.id, f.fingerprint)
    ]
    out.sort(key=lambda f: (-(f.impact_high_micros or 0), f.rule_id, f.entity_id))
    return out


class AutopilotRunner:
    def __init__(
        self,
        session_factory: Callable[[], Session],
        store: SecretStore | None,
        service_name: str,
        runtime: GoogleRuntime,
    ) -> None:
        self._session_factory = session_factory
        self._store = store
        self._service_name = service_name
        self._runtime = runtime

    def tick(self, now: datetime | None = None) -> list[AccountOutcome]:
        now = now or datetime.now(UTC)
        out: list[AccountOutcome] = []
        with self._session_factory() as session:
            settings = load_settings(session)
            if (
                settings.operating_mode is not OperatingMode.AUTOPILOT
                or not settings.autopilot_account_ids
                or not settings.autopilot_rules
            ):
                return out
            for account_id in list(settings.autopilot_account_ids):
                try:
                    out.append(self._run_account(session, account_id, now))
                except Exception:  # one account must not stop the others
                    session.rollback()
                    log.exception("autopilot.account_failed", account_id=account_id)
        return out

    # ------------------------------------------------------------------------

    def _run_account(self, session: Session, account_id: str, now: datetime) -> AccountOutcome:
        result = AccountOutcome(account_id)
        settings = load_settings(session)  # re-read: the user may have changed it
        if account_id not in settings.autopilot_account_ids:
            result.skipped = "not_enrolled"
            return result
        account = session.get(GoogleAdsAccount, account_id)
        if account is None or account.is_manager:
            result.skipped = "account_unavailable"
            return result
        if account.last_synced_at is None or now - _aware(account.last_synced_at) > MAX_DATA_AGE:
            result.skipped = "stale_data"
            return result
        svc = ChangeService(session, self._store, self._service_name, self._runtime)

        # Drafts left from an earlier tick are given up (never applied late).
        for ch in session.scalars(
            select(ChangeRequest).where(
                ChangeRequest.ads_account_id == account.id,
                ChangeRequest.origin == "autopilot",
                ChangeRequest.status.in_(OPEN),
            )
        ).all():
            self._give_up(session, ch, "autopilot:stale_draft")
        session.commit()

        run = latest_run(session, account.id)
        if run is None or _aware(run.started_at) < _aware(account.last_synced_at):
            run_audit(session, account.id, now)  # local only; commits

        remaining = settings.autopilot_daily_limit - used_last_24h(session, account.id, now)
        for finding in candidates(session, settings, account, now):
            if remaining <= 0:
                break
            try:
                drafts = svc.from_finding(account.id, finding.fingerprint, now, origin="autopilot")
            except ServiceError as exc:  # protected term, duplicate, ...: not for the autopilot
                session.rollback()
                log.info("autopilot.skipped", account_id=account.id, code=exc.code)
                continue
            if len(drafts) > remaining:
                for ch in drafts:
                    self._give_up(session, ch, "autopilot:daily_limit")
                session.commit()
                break
            session.commit()
            halted = False
            for i, ch in enumerate(drafts):
                outcome, code = self._validate_and_apply(session, svc, ch, now)
                if outcome == "applied":
                    result.applied.append(ch.id)
                    remaining -= 1
                    continue
                for rest in drafts[i + 1 :]:
                    self._give_up(session, rest, f"{RETRYABLE_PREFIX}{code}")
                session.commit()
                if outcome == "failed":  # Google refused or the outcome is unknown
                    self._stop(session, account, code, ch.id)
                    result.stopped = code
                else:  # budget spent, another apply running, mode changed: try later
                    result.skipped = code
                halted = True
                break
            if halted:
                break
        if result.applied:
            AuditLogRepository(session).record(
                "autopilot.applied",
                entity_type="ads_account",
                entity_id=account.id,
                details={"count": len(result.applied), "changes": result.applied},
            )
            session.commit()
            log.info("autopilot.applied", account_id=account.id, count=len(result.applied))
        return result

    def _validate_and_apply(
        self, session: Session, svc: ChangeService, ch: ChangeRequest, now: datetime
    ) -> tuple[str, str]:
        """("applied", ""), ("failed", code) when Google refused or the outcome is
        unknown, or ("transient", code) when nothing was sent to Google for real."""
        try:
            svc.validate(ch.id, now)
            session.commit()
            if ch.status != "validated":  # nothing changed in Google; not retried until re-enabled
                code = ch.error_code or "validation_failed"
                self._give_up(session, ch, f"{RETRYABLE_PREFIX}{code}")
                session.commit()
                return "failed", code
            svc.apply(ch.id, now, actor="autopilot")
            session.commit()
        except ServiceError as exc:  # raised before any mutate request was sent
            session.rollback()
            session.refresh(ch)
            if ch.status in OPEN:
                self._give_up(session, ch, f"{RETRYABLE_PREFIX}{exc.code}")
                session.commit()
            return "transient", exc.code
        except Exception:  # the apply step recorded "interrupted" before re-raising
            session.rollback()
            session.refresh(ch)
            log.exception("autopilot.apply_crashed", change_id=ch.id)
            return "failed", ch.error_code or "outcome_unknown"
        if ch.status == "applied":
            return "applied", ""
        return "failed", ch.error_code or ch.status

    @staticmethod
    def _give_up(session: Session, ch: ChangeRequest, code: str) -> None:
        if ch.status in OPEN:
            ch.status, ch.error_code = "rejected", code[:120]
            session.add(ChangeEvent(change_id=ch.id, event="rejected", details={"by": code}))

    @staticmethod
    def _stop(session: Session, account: GoogleAdsAccount, code: str, change_id: str) -> None:
        settings = load_settings(session)
        ids = [i for i in settings.autopilot_account_ids if i != account.id]
        SettingsRepository(session).set_many({"autopilot_account_ids": ids})
        AuditLogRepository(session).record(
            "autopilot.stopped",
            entity_type="ads_account",
            entity_id=account.id,
            details={"code": code, "change_id": change_id},
        )
        session.commit()
        log.warning("autopilot.stopped", account_id=account.id, code=code)
