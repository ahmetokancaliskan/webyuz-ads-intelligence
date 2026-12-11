"""Live API diagnostics (ADR-032). Read-only; the user starts each run."""

from __future__ import annotations

from typing import Literal, cast

from fastapi import APIRouter

from webyuz_backend import __version__
from webyuz_backend.api.deps import SessionDep, StateDep
from webyuz_backend.schemas.diagnostics import (
    CheckOut,
    DiagnosticOut,
    GoogleDiagnosticIn,
    MetaDiagnosticIn,
)
from webyuz_backend.services.diagnostics import DiagnosticReport, run_google, run_meta

router = APIRouter(prefix="/diagnostics", tags=["diagnostics"])


def _out(r: DiagnosticReport) -> DiagnosticOut:
    return DiagnosticOut(
        source=cast(Literal["google_ads", "meta_ads"], r.source),
        api_version=r.api_version,
        account_ref=r.account_ref,
        day=r.day,
        started_at=r.started_at,
        operations_used=r.operations_used,
        ok=r.ok,
        failed=r.failed,
        checks=[
            CheckOut(
                name=c.name,
                status=cast(Literal["ok", "error", "skipped"], c.status),
                rows=c.rows,
                code=c.code,
                detail=c.detail,
                ms=c.ms,
            )
            for c in r.checks
        ],
        text=r.text(__version__),
    )


@router.post("/google", response_model=DiagnosticOut)
def google(body: GoogleDiagnosticIn, session: SessionDep, state: StateDep) -> DiagnosticOut:
    report = run_google(
        session, state.secret_store, state.settings.keyring_service, state.google, body.account_id
    )
    return _out(report)


@router.post("/meta", response_model=DiagnosticOut)
def meta(body: MetaDiagnosticIn, session: SessionDep, state: StateDep) -> DiagnosticOut:
    report = run_meta(
        session,
        state.secret_store,
        state.settings.keyring_service,
        state.meta_gateway_factory,
        body.account_id,
    )
    return _out(report)
