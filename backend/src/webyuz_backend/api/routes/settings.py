from __future__ import annotations

from fastapi import APIRouter

from webyuz_backend.api.deps import SessionDep
from webyuz_backend.repositories.audit import AuditLogRepository
from webyuz_backend.repositories.settings import SettingsRepository
from webyuz_backend.schemas.settings import AppSettings, AppSettingsPatch
from webyuz_backend.services.settings import load_settings

router = APIRouter(prefix="/settings", tags=["settings"])


@router.get("", response_model=AppSettings)
def get_settings(session: SessionDep) -> AppSettings:
    return load_settings(session)


@router.patch("", response_model=AppSettings)
def patch_settings(patch: AppSettingsPatch, session: SessionDep) -> AppSettings:
    repo = SettingsRepository(session)
    changes = patch.model_dump(exclude_unset=True, exclude_none=True, mode="json")
    repo.set_many(changes)
    AuditLogRepository(session).record("settings.update", details={"fields": sorted(changes)})
    session.flush()
    return load_settings(session)
