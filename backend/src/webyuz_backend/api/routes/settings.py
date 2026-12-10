from __future__ import annotations

from fastapi import APIRouter

from webyuz_backend.api.deps import SessionDep
from webyuz_backend.repositories.audit import AuditLogRepository
from webyuz_backend.repositories.settings import SettingsRepository
from webyuz_backend.schemas.settings import AppSettings, AppSettingsPatch

router = APIRouter(prefix="/settings", tags=["settings"])


def _load(repo: SettingsRepository) -> AppSettings:
    stored = repo.get_all()
    known = {k: v for k, v in stored.items() if k in AppSettings.model_fields}
    try:
        return AppSettings.model_validate(known)
    except ValueError:
        return AppSettings()  # corrupt/unknown values fall back to safe defaults


@router.get("", response_model=AppSettings)
def get_settings(session: SessionDep) -> AppSettings:
    return _load(SettingsRepository(session))


@router.patch("", response_model=AppSettings)
def patch_settings(patch: AppSettingsPatch, session: SessionDep) -> AppSettings:
    repo = SettingsRepository(session)
    changes = patch.model_dump(exclude_unset=True, exclude_none=True, mode="json")
    repo.set_many(changes)
    AuditLogRepository(session).record("settings.update", details={"fields": sorted(changes)})
    session.flush()
    return _load(repo)
