from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from webyuz_backend.db.models import Client, ClientProfile, GoogleAdsAccount
from webyuz_backend.repositories.audit import AuditLogRepository
from webyuz_backend.repositories.clients import ClientRepository
from webyuz_backend.schemas.clients import ClientCreate, ClientProfileFields, ClientUpdate
from webyuz_backend.services.errors import ConflictError, NotFoundError, ServiceError


class ClientService:
    def __init__(self, session: Session) -> None:
        self.session = session
        self.repo = ClientRepository(session)
        self.audit = AuditLogRepository(session)

    def _check_sector(self, code: str | None) -> None:
        if code is not None and not self.repo.sector_exists(code):
            raise ServiceError("Bilinmeyen sektör.", code="unknown_sector")

    def _check_account_link(self, client_id: str | None, account_id: str | None) -> None:
        if account_id is None:
            return
        account = self.session.get(GoogleAdsAccount, account_id)
        if account is None:
            raise ServiceError("Reklam hesabı bulunamadı.", code="account_not_found")
        if account.is_manager:
            raise ServiceError(
                "Yönetici (MCC) hesabı müşteriye bağlanamaz.", code="manager_account"
            )
        owner = self.session.scalar(
            select(ClientProfile.client_id).where(ClientProfile.ads_account_id == account_id)
        )
        if owner is not None and owner != client_id:
            raise ConflictError(
                "Bu reklam hesabı başka bir müşteriye bağlı.", code="account_already_linked"
            )

    @staticmethod
    def _apply_profile(profile: ClientProfile, data: ClientProfileFields) -> None:
        for field, value in data.model_dump().items():
            setattr(profile, field, value)

    def create(self, data: ClientCreate) -> Client:
        self._check_sector(data.sector_code)
        self._check_account_link(None, data.profile.ads_account_id)
        client = Client(
            name=data.name,
            sector_code=data.sector_code,
            phone=data.phone,
            website=data.website,
            notes=data.notes,
            archived=False,
        )
        profile = ClientProfile()
        self._apply_profile(profile, data.profile)
        client.profile = profile
        client.tags = self.repo.resolve_tags(data.tags)
        self.repo.add(client)
        self.audit.record("client.create", entity_type="client", entity_id=client.id)
        return client

    def get(self, client_id: str) -> Client:
        client = self.repo.get(client_id)
        if client is None:
            raise NotFoundError("Müşteri bulunamadı.")
        return client

    def update(self, client_id: str, data: ClientUpdate) -> Client:
        client = self.get(client_id)
        changes = data.model_dump(exclude_unset=True)
        if "sector_code" in changes:
            self._check_sector(data.sector_code)
        if "name" in changes and data.name is not None:
            self.repo.rename(client, data.name)
        for field in ("sector_code", "phone", "website", "notes"):
            if field in changes:
                setattr(client, field, getattr(data, field))
        if data.archived is not None:
            client.archived = data.archived
        if data.tags is not None:
            client.tags = self.repo.resolve_tags(data.tags)
        if data.profile is not None:
            self._check_account_link(client.id, data.profile.ads_account_id)
            if client.profile is None:
                client.profile = ClientProfile()
            self._apply_profile(client.profile, data.profile)
        try:
            self.session.flush()
        except IntegrityError as exc:
            raise ConflictError("Kayıt çakışması.") from exc
        self.audit.record(
            "client.update",
            entity_type="client",
            entity_id=client.id,
            details={"fields": sorted(changes)},
        )
        return client

    def delete(self, client_id: str) -> None:
        client = self.get(client_id)
        self.repo.delete(client)
        self.audit.record("client.delete", entity_type="client", entity_id=client_id)
