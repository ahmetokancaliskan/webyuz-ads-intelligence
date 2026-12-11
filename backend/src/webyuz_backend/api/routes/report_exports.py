from __future__ import annotations

from fastapi import APIRouter, Response
from fastapi.responses import FileResponse

from webyuz_backend.api.deps import SessionDep, StateDep
from webyuz_backend.reports.render import MEDIA_TYPES
from webyuz_backend.schemas.report_exports import ReportExportIn, ReportExportOut
from webyuz_backend.services.report_exports import (
    create_export,
    delete_export,
    export_file,
    list_exports,
)

router = APIRouter(prefix="/report-exports", tags=["reports"])


@router.post("", response_model=ReportExportOut, status_code=201)
def export(body: ReportExportIn, session: SessionDep, state: StateDep) -> ReportExportOut:
    r = create_export(
        session,
        state.settings.report_dir,
        body.client_id,
        body.date_from,
        body.date_to,
        body.language,
        body.format,
    )
    return ReportExportOut.model_validate(r)


@router.get("", response_model=list[ReportExportOut])
def exports(session: SessionDep, client_id: str | None = None) -> list[ReportExportOut]:
    return [ReportExportOut.model_validate(r) for r in list_exports(session, client_id)]


@router.get("/{report_id}/file")
def download(report_id: str, session: SessionDep, state: StateDep) -> FileResponse:
    r, path = export_file(session, state.settings.report_dir, report_id)
    return FileResponse(path, media_type=MEDIA_TYPES[r.format], filename=r.file_name)


@router.delete("/{report_id}", status_code=204)
def remove(report_id: str, session: SessionDep, state: StateDep) -> Response:
    delete_export(session, state.settings.report_dir, report_id)
    return Response(status_code=204)
