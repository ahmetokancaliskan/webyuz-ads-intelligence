from __future__ import annotations

from sqlalchemy.orm import Session

from webyuz_backend.repositories.settings import SettingsRepository
from webyuz_backend.schemas.settings import AppSettings


def load_settings(session: Session) -> AppSettings:
    stored = SettingsRepository(session).get_all()
    known = {k: v for k, v in stored.items() if k in AppSettings.model_fields}
    try:
        return AppSettings.model_validate(known)
    except ValueError:
        return AppSettings()  # corrupt/unknown values fall back to safe defaults
