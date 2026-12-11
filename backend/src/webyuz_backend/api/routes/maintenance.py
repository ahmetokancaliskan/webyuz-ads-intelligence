from __future__ import annotations

import base64
import binascii
import uuid
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Header, Request, Response
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from starlette.background import BackgroundTask
from starlette.concurrency import run_in_threadpool

from webyuz_backend.api.deps import SessionDep, StateDep
from webyuz_backend.db import maintenance
from webyuz_backend.repositories.audit import AuditLogRepository
from webyuz_backend.services import backup_transfer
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


class ExportIn(BaseModel):
    passphrase: str = Field(min_length=12, max_length=1024)


@router.post("/backups/{name}/export")
def export_backup(name: str, body: ExportIn, state: StateDep, session: SessionDep) -> FileResponse:
    path = backup_transfer.export_backup(
        state.settings.backup_dir, state.settings.data_dir, name, body.passphrase
    )
    AuditLogRepository(session).record("backup.export", entity_type="backup", entity_id=name)
    session.commit()
    return FileResponse(
        path,
        media_type="application/octet-stream",
        filename=name.removesuffix(".db") + backup_transfer.EXPORT_SUFFIX,
        background=BackgroundTask(path.unlink, missing_ok=True),
    )


def _passphrase(header: str | None) -> str:
    """The passphrase travels base64url(UTF-8) in a header (headers are Latin-1 only)."""
    if not header:
        raise ServiceError("Parola gerekli.", code="weak_passphrase")
    try:
        value = base64.urlsafe_b64decode(header + "=" * (-len(header) % 4)).decode("utf-8")
    except (binascii.Error, UnicodeDecodeError) as exc:
        raise ServiceError("Parola okunamadı.", code="weak_passphrase") from exc
    if not 12 <= len(value) <= 1024:
        raise ServiceError("Parola en az 12 karakter olmalı.", code="weak_passphrase")
    return value


@router.post("/backups/import", response_model=BackupOut, status_code=201)
async def import_backup(
    request: Request,
    state: StateDep,
    session: SessionDep,
    x_backup_passphrase: Annotated[str | None, Header()] = None,
) -> BackupOut:
    passphrase = _passphrase(x_backup_passphrase)
    upload = backup_transfer.export_dir(state.settings.data_dir) / f"{uuid.uuid4().hex}.upload"
    size = 0
    try:
        with upload.open("wb") as f:
            async for chunk in request.stream():
                size += len(chunk)
                if size > backup_transfer.MAX_IMPORT_BYTES:
                    raise ServiceError("Dosya çok büyük.", code="too_large")
                f.write(chunk)
    except BaseException:
        upload.unlink(missing_ok=True)
        raise
    info = await run_in_threadpool(
        backup_transfer.import_backup, upload, state.settings.backup_dir, passphrase
    )
    AuditLogRepository(session).record("backup.import", entity_type="backup", entity_id=info.name)
    return BackupOut(**vars_of(info))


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
