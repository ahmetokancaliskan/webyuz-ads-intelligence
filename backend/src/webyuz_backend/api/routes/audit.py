from __future__ import annotations

from datetime import timedelta
from typing import Literal

from fastapi import APIRouter, Response

from webyuz_backend.api.deps import SessionDep
from webyuz_backend.audit.engine import latest_run, run_audit, set_state
from webyuz_backend.audit.views import inbox, run_out
from webyuz_backend.db.base import utcnow
from webyuz_backend.db.models import GoogleAdsAccount
from webyuz_backend.schemas.audit import (
    AuditRunOut,
    AuditRunRequest,
    FindingStateRequest,
    InboxOut,
)
from webyuz_backend.services.errors import NotFoundError, ServiceError

router = APIRouter(tags=["audit"])


@router.post("/audit/run", response_model=AuditRunOut)
def run(body: AuditRunRequest, session: SessionDep) -> AuditRunOut:
    result = run_audit(session, body.account_id)
    return run_out(session, result.run)


@router.get("/audit/latest", response_model=AuditRunOut | None)
def latest(account_id: str, session: SessionDep) -> AuditRunOut | None:
    r = latest_run(session, account_id)
    return run_out(session, r) if r else None


@router.get("/audit/findings", response_model=InboxOut)
def findings(
    session: SessionDep, status: Literal["open", "accepted", "rejected", "snoozed", "all"] = "open"
) -> InboxOut:
    return inbox(session, status)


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
