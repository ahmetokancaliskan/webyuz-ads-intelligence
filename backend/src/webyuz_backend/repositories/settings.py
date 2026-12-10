from __future__ import annotations

from typing import Any

from sqlalchemy import select

from webyuz_backend.db.models import ApplicationSetting
from webyuz_backend.repositories.base import Repository


class SettingsRepository(Repository):
    def get_all(self) -> dict[str, Any]:
        rows = self.session.scalars(select(ApplicationSetting)).all()
        return {r.key: r.value for r in rows}

    def set_many(self, values: dict[str, Any]) -> None:
        for key, value in values.items():
            row = self.session.get(ApplicationSetting, key)
            if row is None:
                self.session.add(ApplicationSetting(key=key, value=value))
            else:
                row.value = value
