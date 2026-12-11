"""Client report exports (Phase 6, ADR-025): build from local data, render to
CSV / Excel / PDF, keep the file in the data folder and a row in ``reports``."""

from __future__ import annotations

import hashlib
import os
import re
from datetime import date
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from webyuz_backend.db.models import Client, ReportFile
from webyuz_backend.reports.builder import build_report
from webyuz_backend.reports.render import RENDERERS
from webyuz_backend.reports.texts import Language
from webyuz_backend.repositories.audit import AuditLogRepository
from webyuz_backend.services.errors import NotFoundError, UnavailableError
from webyuz_backend.text import search_key

KEEP_PER_CLIENT = 50


def _slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", search_key(name)).strip("-")[:60] or "rapor"


def _path(report_dir: Path, r: ReportFile) -> Path:
    return report_dir / f"{r.id}.{r.format}"


def create_export(
    session: Session,
    report_dir: Path,
    client_id: str,
    date_from: date,
    date_to: date,
    language: Language,
    fmt: str,
) -> ReportFile:
    data = build_report(session, client_id, date_from, date_to, language)
    content = RENDERERS[fmt](data)
    client_slug = _slug(data.client_name)
    row = ReportFile(
        client_id=client_id,
        ads_account_id=None,
        date_from=date_from,
        date_to=date_to,
        language=language,
        format=fmt,
        file_name=f"WebYuz_{client_slug}_{date_from.isoformat()}_{date_to.isoformat()}_{language}.{fmt}",
        bytes=len(content),
        sha256=hashlib.sha256(content).hexdigest(),
        coverage_complete=data.coverage_complete,
    )
    client = session.get(Client, client_id)
    row.ads_account_id = client.profile.ads_account_id if client and client.profile else None
    session.add(row)
    session.flush()
    report_dir.mkdir(parents=True, exist_ok=True)
    target = _path(report_dir, row)
    tmp = target.with_suffix(target.suffix + ".tmp")
    try:
        tmp.write_bytes(content)
        os.replace(tmp, target)
    except OSError as exc:
        tmp.unlink(missing_ok=True)
        raise UnavailableError("Rapor dosyası yazılamadı.", code="report_write_failed") from exc
    AuditLogRepository(session).record(
        "report.exported",
        entity_type="report",
        entity_id=row.id,
        details={"format": fmt, "language": language, "bytes": len(content)},
    )
    _prune(session, report_dir, client_id)
    return row


def _prune(session: Session, report_dir: Path, client_id: str) -> None:
    old = list(
        session.scalars(
            select(ReportFile)
            .where(ReportFile.client_id == client_id)
            .order_by(ReportFile.created_at.desc())
            .offset(KEEP_PER_CLIENT)
        )
    )
    for r in old:
        _path(report_dir, r).unlink(missing_ok=True)
        session.delete(r)


def list_exports(session: Session, client_id: str | None) -> list[ReportFile]:
    q = select(ReportFile).order_by(ReportFile.created_at.desc()).limit(200)
    if client_id:
        q = q.where(ReportFile.client_id == client_id)
    return list(session.scalars(q))


def export_file(session: Session, report_dir: Path, report_id: str) -> tuple[ReportFile, Path]:
    r = session.get(ReportFile, report_id)
    if r is None:
        raise NotFoundError("Rapor bulunamadı.", code="report_not_found")
    p = _path(report_dir, r).resolve()
    if p.parent != report_dir.resolve() or not p.is_file():
        raise NotFoundError("Rapor dosyası bulunamadı.", code="report_file_missing")
    return r, p


def delete_export(session: Session, report_dir: Path, report_id: str) -> None:
    r = session.get(ReportFile, report_id)
    if r is None:
        raise NotFoundError("Rapor bulunamadı.", code="report_not_found")
    _path(report_dir, r).unlink(missing_ok=True)
    session.delete(r)
    AuditLogRepository(session).record("report.deleted", entity_type="report", entity_id=report_id)
