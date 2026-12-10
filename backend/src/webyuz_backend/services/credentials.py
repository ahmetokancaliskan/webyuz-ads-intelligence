"""Global application credentials (Google API project configuration).

Values are written to the OS vault and never returned by the API. Only
"configured / not configured" and the last update time are exposed.
"""

from __future__ import annotations

from sqlalchemy.orm import Session

from webyuz_backend.repositories.audit import AuditLogRepository
from webyuz_backend.repositories.secret_refs import SecretRefRepository
from webyuz_backend.schemas.credentials import (
    CredentialKind,
    CredentialsOverview,
    CredentialStatus,
    validate_credential,
)
from webyuz_backend.services.errors import ServiceError, UnavailableError
from webyuz_backend.vault.store import SecretStore, SecretStoreError

SCOPE = "global"


class CredentialService:
    def __init__(self, session: Session, store: SecretStore | None, service_name: str) -> None:
        self.session = session
        self.store = store
        self.service_name = service_name
        self.refs = SecretRefRepository(session)
        self.audit = AuditLogRepository(session)

    def _require_store(self) -> SecretStore:
        if self.store is None:
            raise UnavailableError(
                "Güvenli kimlik bilgisi deposu kullanılamıyor.", code="secure_store_unavailable"
            )
        return self.store

    def overview(self) -> CredentialsOverview:
        refs = {r.kind: r for r in self.refs.list_scope(SCOPE)}
        items = [
            CredentialStatus(
                kind=k,
                configured=k.value in refs,
                updated_at=refs[k.value].updated_at if k.value in refs else None,
            )
            for k in CredentialKind
        ]
        return CredentialsOverview(
            secure_store_available=self.store is not None,
            backend=self.store.backend_name if self.store else None,
            items=items,
        )

    def set(self, kind: CredentialKind, value: str) -> None:
        store = self._require_store()
        value = value.strip()
        if not validate_credential(kind, value):
            raise ServiceError("Değer beklenen biçimde değil.", code="invalid_credential_format")
        username = f"{SCOPE}:{kind.value}"
        try:
            store.set(self.service_name, username, value)
        except SecretStoreError as exc:
            raise UnavailableError(
                "Kimlik bilgisi kaydedilemedi.", code="vault_write_failed"
            ) from exc
        self.refs.upsert(kind.value, SCOPE, self.service_name, username)
        self.audit.record("credential.set", entity_type="credential", entity_id=kind.value)

    def delete(self, kind: CredentialKind) -> None:
        store = self._require_store()
        ref = self.refs.get(kind.value, SCOPE)
        if ref is None:
            return
        try:
            store.delete(ref.vault_service, ref.vault_username)
        except SecretStoreError as exc:
            raise UnavailableError(
                "Kimlik bilgisi silinemedi.", code="vault_delete_failed"
            ) from exc
        self.refs.delete(ref)
        self.audit.record("credential.delete", entity_type="credential", entity_id=kind.value)

    def read_for_internal_use(self, kind: CredentialKind) -> str | None:
        """For backend integrations only (Phase 2). Never expose through the API."""
        store = self._require_store()
        ref = self.refs.get(kind.value, SCOPE)
        if ref is None:
            return None
        return store.get(ref.vault_service, ref.vault_username)
