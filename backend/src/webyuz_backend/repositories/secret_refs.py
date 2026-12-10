from __future__ import annotations

from sqlalchemy import select

from webyuz_backend.db.models import SecretRef
from webyuz_backend.repositories.base import Repository


class SecretRefRepository(Repository):
    def get(self, kind: str, scope: str = "global") -> SecretRef | None:
        return self.session.scalar(
            select(SecretRef).where(SecretRef.kind == kind, SecretRef.scope == scope)
        )

    def list_scope(self, scope: str = "global") -> list[SecretRef]:
        return list(self.session.scalars(select(SecretRef).where(SecretRef.scope == scope)).all())

    def upsert(self, kind: str, scope: str, service: str, username: str) -> SecretRef:
        ref = self.get(kind, scope)
        if ref is None:
            ref = SecretRef(kind=kind, scope=scope, vault_service=service, vault_username=username)
            self.session.add(ref)
        else:
            ref.vault_service = service
            ref.vault_username = username
        self.session.flush()
        return ref

    def delete(self, ref: SecretRef) -> None:
        self.session.delete(ref)
