from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Response
from pydantic import BaseModel

from webyuz_backend.api.deps import SessionDep, StateDep
from webyuz_backend.db import maintenance
from webyuz_backend.repositories.audit import AuditLogRepository
from webyuz_backend.services.errors import NotFoundError, ServiceError

router = APIRouter(prefix="/maintenance", tags=["maintenance"])


class BackupOut(BaseModel):
    name: str
    size_bytes: int
    created_at: datetime


class IntegrityOut(BaseModel):
    ok: bool
    integrity: list[str]
    foreign_key_violations: int


class AuditEntryOut(BaseModel):
    id: str
    occurred_at: datetime
    actor: str
    action: str
    entity_type: str | None
    entity_id: str | None


@router.get("/backups", response_model=list[BackupOut])
def list_backups(state: StateDep) -> list[BackupOut]:
    return [BackupOut(**vars_of(b)) for b in maintenance.list_backups(state.settings.backup_dir)]


@router.post("/backups", response_model=BackupOut, status_code=201)
def create_backup(state: StateDep, session: SessionDep) -> BackupOut:
    try:
        info = maintenance.create_backup(state.settings.db_path, state.settings.backup_dir)
    except maintenance.BackupError as exc:
        raise ServiceError("Yedek oluşturulamadı.", code="backup_failed") from exc
    AuditLogRepository(session).record("backup.create", entity_type="backup", entity_id=info.name)
    return BackupOut(**vars_of(info))


@router.post("/backups/{name}/restore", status_code=202)
def stage_restore(name: str, state: StateDep, session: SessionDep) -> Response:
    try:
        maintenance.stage_restore(state.settings.db_path, state.settings.backup_dir, name)
    except maintenance.BackupError as exc:
        raise NotFoundError("Yedek bulunamadı veya bozuk.", code="backup_invalid") from exc
    AuditLogRepository(session).record(
        "backup.restore_staged", entity_type="backup", entity_id=name
    )
    return Response(status_code=202)


@router.get("/integrity", response_model=IntegrityOut)
def integrity(state: StateDep) -> IntegrityOut:
    r = maintenance.check_integrity(state.settings.db_path)
    return IntegrityOut(
        ok=r.ok, integrity=r.integrity, foreign_key_violations=r.foreign_key_violations
    )


@router.get("/audit-log", response_model=list[AuditEntryOut])
def audit_log(session: SessionDep, limit: int = 100) -> list[AuditEntryOut]:
    limit = max(1, min(limit, 500))
    return [
        AuditEntryOut(
            id=e.id,
            occurred_at=e.occurred_at,
            actor=e.actor,
            action=e.action,
            entity_type=e.entity_type,
            entity_id=e.entity_id,
        )
        for e in AuditLogRepository(session).recent(limit)
    ]


def vars_of(b: maintenance.BackupInfo) -> dict[str, object]:
    return {"name": b.name, "size_bytes": b.size_bytes, "created_at": b.created_at}
