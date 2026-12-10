from __future__ import annotations

from datetime import timedelta

from fastapi import APIRouter, Response
from sqlalchemy import select

from webyuz_backend.api.deps import SessionDep
from webyuz_backend.audit.engine import latest_run, run_audit, set_state, states_for
from webyuz_backend.db.base import utcnow
from webyuz_backend.db.models import AuditFinding, AuditRun, GoogleAdsAccount
from webyuz_backend.schemas.audit import (
    AuditRunOut,
    AuditRunRequest,
    FindingOut,
    FindingStateRequest,
)
from webyuz_backend.services.errors import NotFoundError, ServiceError

router = APIRouter(tags=["audit"])


def _out(session: SessionDep, run: AuditRun) -> AuditRunOut:
    account = session.get(GoogleAdsAccount, run.ads_account_id)
    states = states_for(session, run.ads_account_id)
    findings = session.scalars(select(AuditFinding).where(AuditFinding.run_id == run.id)).all()
    order = {"critical": 0, "high": 1, "medium": 2, "low": 3, "info": 4}
    rows = sorted(
        findings, key=lambda f: (order[f.severity], -(f.impact_high_micros or 0), f.rule_id)
    )
    return AuditRunOut(
        id=run.id,
        account_id=run.ads_account_id,
        currency_code=account.currency_code if account else None,
        started_at=run.started_at,
        date_from=run.date_from,
        date_to=run.date_to,
        rule_set_version=run.rule_set_version,
        health_score=run.health_score,
        coverage=run.coverage,
        category_scores=run.category_scores,
        skipped_rules=run.skipped_rules,
        rules_run=run.rules_run,
        findings=[
            FindingOut(
                fingerprint=f.fingerprint,
                rule_id=f.rule_id,
                rule_version=f.rule_version,
                category=f.category,
                severity=f.severity,
                confidence=f.confidence,
                entity_type=f.entity_type,
                entity_id=f.entity_id,
                entity_label=f.entity_label,
                evidence=f.evidence,
                impact_low_micros=f.impact_low_micros,
                impact_high_micros=f.impact_high_micros,
                state=st.status if (st := states.get(f.fingerprint)) else None,
                snooze_until=st.snooze_until if st else None,
            )
            for f in rows
        ],
    )


@router.post("/audit/run", response_model=AuditRunOut)
def run(body: AuditRunRequest, session: SessionDep) -> AuditRunOut:
    result = run_audit(session, body.account_id)
    return _out(session, result.run)


@router.get("/audit/latest", response_model=AuditRunOut | None)
def latest(account_id: str, session: SessionDep) -> AuditRunOut | None:
    r = latest_run(session, account_id)
    return _out(session, r) if r else None


@router.put("/audit/findings/state", status_code=204)
def finding_state(body: FindingStateRequest, session: SessionDep) -> Response:
    if session.get(GoogleAdsAccount, body.account_id) is None:
        raise NotFoundError("Reklam hesabı bulunamadı.", code="account_not_found")
    snooze = None
    if body.status == "snoozed":
        if body.snooze_days is None:
            raise ServiceError("Erteleme için gün sayısı gerekli.", code="snooze_days_required")
        snooze = utcnow() + timedelta(days=body.snooze_days)
    set_state(session, body.account_id, body.fingerprint, body.status, snooze)
    return Response(status_code=204)
