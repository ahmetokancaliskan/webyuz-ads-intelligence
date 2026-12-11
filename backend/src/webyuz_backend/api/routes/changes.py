"""Controlled changes (Phase 5, ADR-022). Every route is a user action; nothing here
is reachable from AI output."""

from __future__ import annotations

from collections.abc import Sequence

from fastapi import APIRouter, Query

from webyuz_backend.api.deps import SessionDep, StateDep
from webyuz_backend.db.models import ChangeRequest
from webyuz_backend.schemas.changes import (
    ChangeEventOut,
    ChangeList,
    ChangeOut,
    FromFindingIn,
    NegativeIn,
)
from webyuz_backend.schemas.settings import OperatingMode
from webyuz_backend.services.changes import VALIDATION_TTL, ChangeService
from webyuz_backend.services.settings import load_settings

router = APIRouter(prefix="/changes", tags=["changes"])


def _svc(session: SessionDep, state: StateDep) -> ChangeService:
    return ChangeService(session, state.secret_store, state.settings.keyring_service, state.google)


def _out(svc: ChangeService, rows: Sequence[ChangeRequest]) -> list[ChangeOut]:
    events = svc.events([r.id for r in rows])
    out: list[ChangeOut] = []
    for r in rows:
        item = ChangeOut.model_validate(r)
        if r.status == "validated" and r.validated_at is not None:
            item.validation_expires_at = r.validated_at + VALIDATION_TTL
        item.events = [ChangeEventOut.model_validate(e) for e in events[r.id]]
        out.append(item)
    return out


@router.get("", response_model=ChangeList)
def list_changes(
    session: SessionDep,
    state: StateDep,
    account_id: str | None = Query(default=None, max_length=36),
) -> ChangeList:
    svc = _svc(session, state)
    mode = load_settings(session).operating_mode
    return ChangeList(
        items=_out(svc, svc.list_changes(account_id)),
        assistant_mode=mode in (OperatingMode.ASSISTANT, OperatingMode.AUTOPILOT),
    )


@router.post("/from-finding", response_model=list[ChangeOut])
def from_finding(body: FromFindingIn, session: SessionDep, state: StateDep) -> list[ChangeOut]:
    svc = _svc(session, state)
    return _out(svc, svc.from_finding(body.account_id, body.fingerprint))


@router.post("/negative", response_model=ChangeOut)
def create_negative(body: NegativeIn, session: SessionDep, state: StateDep) -> ChangeOut:
    svc = _svc(session, state)
    ch = svc.create_negative(body.account_id, body.campaign_id, body.text, body.match_type)
    return _out(svc, [ch])[0]


@router.post("/{change_id}/validate", response_model=ChangeOut)
def validate(change_id: str, session: SessionDep, state: StateDep) -> ChangeOut:
    svc = _svc(session, state)
    return _out(svc, [svc.validate(change_id)])[0]


@router.post("/{change_id}/apply", response_model=ChangeOut)
def apply(change_id: str, session: SessionDep, state: StateDep) -> ChangeOut:
    svc = _svc(session, state)
    return _out(svc, [svc.apply(change_id)])[0]


@router.post("/{change_id}/reject", response_model=ChangeOut)
def reject(change_id: str, session: SessionDep, state: StateDep) -> ChangeOut:
    svc = _svc(session, state)
    return _out(svc, [svc.reject(change_id)])[0]


@router.post("/{change_id}/revert", response_model=ChangeOut)
def revert(change_id: str, session: SessionDep, state: StateDep) -> ChangeOut:
    svc = _svc(session, state)
    return _out(svc, [svc.revert(change_id)])[0]
