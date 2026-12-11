"""Web site audit (Phase 6, ADR-023). Starts a background run; the UI polls."""

from __future__ import annotations

from fastapi import APIRouter, Query, status

from webyuz_backend.api.deps import SessionDep, StateDep
from webyuz_backend.db.models import SiteAudit
from webyuz_backend.schemas.site_audit import SiteAuditIn, SiteAuditOut
from webyuz_backend.services.site_audit import get_audit, latest_audit, start_audit

router = APIRouter(prefix="/site-audits", tags=["site-audit"])


@router.post("", response_model=SiteAuditOut, status_code=status.HTTP_202_ACCEPTED)
def start(body: SiteAuditIn, session: SessionDep, state: StateDep) -> SiteAudit:
    audit = start_audit(
        session, body.client_id, pagespeed=body.pagespeed, measurement=body.measurement
    )
    session.commit()
    state.site_audit.submit(audit.id)
    return get_audit(session, audit.id)


@router.get("/latest", response_model=SiteAuditOut | None)
def latest(
    session: SessionDep, client_id: str = Query(min_length=1, max_length=36)
) -> SiteAudit | None:
    return latest_audit(session, client_id)


@router.get("/{audit_id}", response_model=SiteAuditOut)
def get(audit_id: str, session: SessionDep) -> SiteAudit:
    return get_audit(session, audit_id)
