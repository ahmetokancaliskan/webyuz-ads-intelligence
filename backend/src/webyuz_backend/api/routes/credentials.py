from __future__ import annotations

from fastapi import APIRouter, Response

from webyuz_backend.api.deps import SessionDep, StateDep
from webyuz_backend.schemas.credentials import CredentialIn, CredentialKind, CredentialsOverview
from webyuz_backend.services.credentials import CredentialService

router = APIRouter(prefix="/credentials", tags=["credentials"])


def _svc(session: SessionDep, state: StateDep) -> CredentialService:
    return CredentialService(session, state.secret_store, state.settings.keyring_service)


@router.get("", response_model=CredentialsOverview)
def overview(session: SessionDep, state: StateDep) -> CredentialsOverview:
    return _svc(session, state).overview()


@router.put("/{kind}", status_code=204)
def set_credential(
    kind: CredentialKind, body: CredentialIn, session: SessionDep, state: StateDep
) -> Response:
    _svc(session, state).set(kind, body.value.get_secret_value())
    return Response(status_code=204)


@router.delete("/{kind}", status_code=204)
def delete_credential(kind: CredentialKind, session: SessionDep, state: StateDep) -> Response:
    _svc(session, state).delete(kind)
    return Response(status_code=204)
