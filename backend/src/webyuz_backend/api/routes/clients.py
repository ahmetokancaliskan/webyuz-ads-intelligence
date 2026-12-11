from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Query, Response

from webyuz_backend.api.deps import SessionDep
from webyuz_backend.repositories.clients import ClientRepository
from webyuz_backend.schemas.clients import (
    ClientCreate,
    ClientList,
    ClientOut,
    ClientUpdate,
    SectorOut,
    TagOut,
)
from webyuz_backend.sectors import definition_for
from webyuz_backend.services.clients import ClientService

router = APIRouter(tags=["clients"])


@router.get("/clients", response_model=ClientList)
def list_clients(
    session: SessionDep,
    q: Annotated[str | None, Query(max_length=100)] = None,
    include_archived: bool = False,
    sector: Annotated[str | None, Query(max_length=48)] = None,
    tag: Annotated[str | None, Query(max_length=64)] = None,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> ClientList:
    items, total = ClientRepository(session).search(
        query=q,
        include_archived=include_archived,
        sector_code=sector,
        tag=tag,
        limit=limit,
        offset=offset,
    )
    return ClientList(items=[ClientOut.model_validate(c) for c in items], total=total)


@router.post("/clients", response_model=ClientOut, status_code=201)
def create_client(body: ClientCreate, session: SessionDep) -> ClientOut:
    return ClientOut.model_validate(ClientService(session).create(body))


@router.get("/clients/{client_id}", response_model=ClientOut)
def get_client(client_id: str, session: SessionDep) -> ClientOut:
    return ClientOut.model_validate(ClientService(session).get(client_id))


@router.patch("/clients/{client_id}", response_model=ClientOut)
def update_client(client_id: str, body: ClientUpdate, session: SessionDep) -> ClientOut:
    return ClientOut.model_validate(ClientService(session).update(client_id, body))


@router.delete("/clients/{client_id}", status_code=204)
def delete_client(client_id: str, session: SessionDep) -> Response:
    ClientService(session).delete(client_id)
    return Response(status_code=204)


@router.get("/sectors", response_model=list[SectorOut])
def list_sectors(session: SessionDep) -> list[SectorOut]:
    return [
        SectorOut(
            code=s.code,
            name_tr=s.name_tr,
            name_en=s.name_en,
            profile=definition_for(session, s.code),
        )
        for s in ClientRepository(session).list_sectors()
    ]


@router.get("/tags", response_model=list[TagOut])
def list_tags(session: SessionDep) -> list[TagOut]:
    return [TagOut.model_validate(t) for t in ClientRepository(session).list_tags()]
