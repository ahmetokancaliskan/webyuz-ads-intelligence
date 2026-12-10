"""Runs every registered rule over one account and stores the result."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

import webyuz_backend.audit.rules  # noqa: F401  (registers the rules)
from webyuz_backend.audit.context import load_context
from webyuz_backend.audit.model import REGISTRY, SEVERITY_ORDER, Finding
from webyuz_backend.audit.scoring import Score, score
from webyuz_backend.db.base import utcnow
from webyuz_backend.db.models import AuditFinding, AuditRun, FindingState, GoogleAdsAccount
from webyuz_backend.logging_setup import get_logger
from webyuz_backend.services.errors import ConflictError, NotFoundError
from webyuz_backend.services.sync import account_today

log = get_logger("webyuz.audit")

KEEP_RUNS_PER_ACCOUNT = 20


def rule_set_version() -> str:
    spec = ",".join(
        f"{r.rule_id}@{r.version}" for r in sorted(REGISTRY.values(), key=lambda r: r.rule_id)
    )
    return hashlib.sha256(spec.encode()).hexdigest()[:12]


@dataclass(slots=True)
class RunResult:
    run: AuditRun
    findings: list[Finding]
    score: Score


def _active_states(session: Session, account_id: str, now: datetime) -> dict[str, FindingState]:
    states = {
        s.fingerprint: s
        for s in session.scalars(
            select(FindingState).where(FindingState.ads_account_id == account_id)
        )
    }
    # An expired snooze is no decision any more.
    return {
        k: s
        for k, s in states.items()
        if not (
            s.status == "snoozed" and s.snooze_until is not None and _aware(s.snooze_until) <= now
        )
    }


def _aware(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


def run_audit(session: Session, account_id: str, now: datetime | None = None) -> RunResult:
    now = now or utcnow()
    account = session.get(GoogleAdsAccount, account_id)
    if account is None:
        raise NotFoundError("Reklam hesabı bulunamadı.", code="account_not_found")
    if account.is_manager:
        raise ConflictError(
            "MCC hesapları denetlenmez; alt hesapları seçin.", code="manager_account"
        )
    if account.last_synced_at is None:
        raise ConflictError("Denetim için önce hesabı senkronize edin.", code="not_synced")
    today = account_today(account, now)
    ctx = load_context(session, account, today)
    if ctx.synced_to is not None and ctx.synced_to < today:
        ctx = load_context(session, account, ctx.synced_to)  # audit what was synced

    findings: list[Finding] = []
    skipped: list[dict[str, str]] = []
    scored: set[str] = set()
    rules_run = 0
    for r in sorted(REGISTRY.values(), key=lambda r: r.rule_id):
        missing = r.required - ctx.available
        if missing:
            skipped.append({"rule_id": r.rule_id, "reason": "missing_data"})
            continue
        try:
            produced = list(r.fn(ctx))
        except Exception:  # one broken rule must not sink the audit
            log.exception("audit.rule_failed", rule=r.rule_id)
            skipped.append({"rule_id": r.rule_id, "reason": "error"})
            continue
        rules_run += 1
        scored.add(r.category)
        for f in produced:
            f.rule_version, f.category = r.version, r.category
            findings.append(f)

    states = _active_states(session, account.id, now)
    counted = [
        f
        for f in findings
        if states.get(f.fingerprint, None) is None or states[f.fingerprint].status != "rejected"
    ]
    s = score(counted, scored)
    findings.sort(
        key=lambda f: (SEVERITY_ORDER[f.severity], -(f.impact_high_micros or 0), f.rule_id)
    )

    run = AuditRun(
        ads_account_id=account.id,
        started_at=now,
        finished_at=utcnow(),
        date_from=ctx.date_from,
        date_to=ctx.date_to,
        rule_set_version=rule_set_version(),
        health_score=s.overall,
        coverage=s.coverage,
        category_scores=s.categories,
        skipped_rules=skipped,
        rules_run=rules_run,
    )
    session.add(run)
    session.flush()
    for f in findings:
        session.add(
            AuditFinding(
                run_id=run.id,
                fingerprint=f.fingerprint[:600],
                rule_id=f.rule_id,
                rule_version=f.rule_version,
                category=f.category,
                severity=f.severity,
                confidence=f.confidence,
                entity_type=f.entity_type,
                entity_id=f.entity_id[:520],
                entity_label=f.entity_label[:600],
                evidence=f.evidence,
                impact_low_micros=f.impact_low_micros,
                impact_high_micros=f.impact_high_micros,
            )
        )
    _prune(session, account.id)
    session.commit()
    log.info(
        "audit.run", account_id=account.id, findings=len(findings), score=s.overall, rules=rules_run
    )
    return RunResult(run, findings, s)


def _prune(session: Session, account_id: str) -> None:
    keep = list(
        session.scalars(
            select(AuditRun.id)
            .where(AuditRun.ads_account_id == account_id)
            .order_by(AuditRun.started_at.desc())
            .limit(KEEP_RUNS_PER_ACCOUNT)
        )
    )
    session.execute(
        delete(AuditRun).where(AuditRun.ads_account_id == account_id, AuditRun.id.not_in(keep))
    )


def latest_run(session: Session, account_id: str) -> AuditRun | None:
    return session.scalar(
        select(AuditRun)
        .where(AuditRun.ads_account_id == account_id)
        .order_by(AuditRun.started_at.desc())
        .limit(1)
    )


def set_state(
    session: Session,
    account_id: str,
    fingerprint: str,
    status: str | None,
    snooze_until: datetime | None,
) -> None:
    existing = session.get(FindingState, (account_id, fingerprint))
    if status is None:
        if existing is not None:
            session.delete(existing)
    elif existing is None:
        session.add(
            FindingState(
                ads_account_id=account_id,
                fingerprint=fingerprint,
                status=status,
                snooze_until=snooze_until,
            )
        )
    else:
        existing.status, existing.snooze_until, existing.updated_at = status, snooze_until, utcnow()
    session.commit()


def states_for(
    session: Session, account_id: str, now: datetime | None = None
) -> dict[str, FindingState]:
    return _active_states(session, account_id, now or utcnow())
