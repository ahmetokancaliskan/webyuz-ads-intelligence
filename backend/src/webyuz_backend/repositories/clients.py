from __future__ import annotations

from collections.abc import Sequence

from sqlalchemy import func, select

from webyuz_backend.db.models import Client, ClientProfile, SectorProfile, Tag
from webyuz_backend.repositories.base import Repository
from webyuz_backend.text import search_key


class ClientRepository(Repository):
    def search(
        self,
        *,
        query: str | None = None,
        include_archived: bool = False,
        sector_code: str | None = None,
        tag: str | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> tuple[list[Client], int]:
        stmt = select(Client)
        if not include_archived:
            stmt = stmt.where(Client.archived.is_(False))
        if query:
            # every word must appear (any order): "cicekci antalya" matches "Antalya Çiçekçi"
            for word in search_key(query).split()[:8]:
                escaped = word.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
                stmt = stmt.where(Client.search_key.like(f"%{escaped}%", escape="\\"))
        if sector_code:
            stmt = stmt.where(Client.sector_code == sector_code)
        if tag:
            stmt = stmt.where(Client.tags.any(Tag.name == tag))
        total = self.session.scalar(select(func.count()).select_from(stmt.subquery())) or 0
        rows = self.session.scalars(
            stmt.order_by(Client.search_key, Client.id).limit(limit).offset(offset)
        ).unique()
        return list(rows.all()), total

    def get(self, client_id: str) -> Client | None:
        return self.session.get(Client, client_id)

    def add(self, client: Client) -> Client:
        client.search_key = search_key(client.name)
        if client.profile is None:
            client.profile = ClientProfile()
        self.session.add(client)
        self.session.flush()
        return client

    def rename(self, client: Client, name: str) -> None:
        client.name = name
        client.search_key = search_key(name)

    def delete(self, client: Client) -> None:
        self.session.delete(client)

    def resolve_tags(self, names: Sequence[str]) -> list[Tag]:
        unique = list(dict.fromkeys(names))
        if not unique:
            return []
        existing = {
            t.name: t for t in self.session.scalars(select(Tag).where(Tag.name.in_(unique)))
        }
        tags: list[Tag] = []
        for n in unique:
            tag = existing.get(n)
            if tag is None:
                tag = Tag(name=n)
                self.session.add(tag)
            tags.append(tag)
        return tags

    def list_tags(self) -> list[Tag]:
        return list(self.session.scalars(select(Tag).order_by(Tag.name)).all())

    def sector_exists(self, code: str) -> bool:
        return self.session.get(SectorProfile, code) is not None

    def list_sectors(self) -> list[SectorProfile]:
        return list(
            self.session.scalars(select(SectorProfile).order_by(SectorProfile.name_tr)).all()
        )
