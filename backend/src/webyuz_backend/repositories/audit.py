from __future__ import annotations

from typing import Any

from sqlalchemy import select

from webyuz_backend.db.models import AuditLogEntry
from webyuz_backend.repositories.base import Repository
from webyuz_backend.security.redaction import redact


class AuditLogRepository(Repository):
    def record(
        self,
        action: str,
        *,
        entity_type: str | None = None,
        entity_id: str | None = None,
        details: dict[str, Any] | None = None,
    ) -> None:
        self.session.add(
            AuditLogEntry(
                action=action,
                entity_type=entity_type,
                entity_id=entity_id,
                details=redact(details or {}),
            )
        )

    def recent(self, limit: int = 100) -> list[AuditLogEntry]:
        stmt = select(AuditLogEntry).order_by(AuditLogEntry.occurred_at.desc()).limit(limit)
        return list(self.session.scalars(stmt).all())
