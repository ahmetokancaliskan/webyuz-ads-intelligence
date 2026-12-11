from __future__ import annotations

from fastapi import APIRouter, Response
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from webyuz_backend.api.deps import SessionDep, StateDep
from webyuz_backend.db.models import AccountAccess, GoogleAdsAccount
from webyuz_backend.schemas.google import (
    AccessPathOut,
    AdsAccountOut,
    AuthorizationFlowOut,
    AuthorizationStartOut,
    ConnectionOut,
    DiscoveryFailureOut,
    DiscoveryOut,
    RemoveOut,
)
from webyuz_backend.services.google_connections import GoogleConnectionService

router = APIRouter(prefix="/google", tags=["google"])


def _svc(session: SessionDep, state: StateDep) -> GoogleConnectionService:
    return GoogleConnectionService(
        session, state.secret_store, state.settings.keyring_service, state.google
    )


@router.get("/connections", response_model=list[ConnectionOut])
def list_connections(session: SessionDep, state: StateDep) -> list[ConnectionOut]:
    out = []
    for conn, count in _svc(session, state).list():
        item = ConnectionOut.model_validate(conn)
        item.account_count = count
        out.append(item)
    return out


@router.post("/connections/authorize", response_model=AuthorizationStartOut, status_code=201)
def start_authorization(session: SessionDep, state: StateDep) -> AuthorizationStartOut:
    start = _svc(session, state).start_authorization(state.session_factory)
    return AuthorizationStartOut(
        flow_id=start.flow_id,
        authorization_url=start.authorization_url,
        browser_opened=start.browser_opened,
    )


@router.post(
    "/connections/{connection_id}/authorize-measurement",
    response_model=AuthorizationStartOut,
    status_code=201,
)
def start_measurement_authorization(
    connection_id: str, session: SessionDep, state: StateDep
) -> AuthorizationStartOut:
    """Optional read-only GA4 + Tag Manager access for an existing connection (ADR-024)."""
    start = _svc(session, state).start_authorization(
        state.session_factory, add_measurement_to=connection_id
    )
    return AuthorizationStartOut(
        flow_id=start.flow_id,
        authorization_url=start.authorization_url,
        browser_opened=start.browser_opened,
    )


@router.get("/connections/authorize/{flow_id}", response_model=AuthorizationFlowOut)
def flow_status(flow_id: str, session: SessionDep, state: StateDep) -> AuthorizationFlowOut:
    flow = _svc(session, state).flow(flow_id)
    return AuthorizationFlowOut(
        flow_id=flow.id,
        status=flow.status.value,
        error_code=flow.error_code,
        connection_id=flow.connection_id,
    )


@router.delete("/connections/authorize/{flow_id}", status_code=204)
def cancel_flow(flow_id: str, session: SessionDep, state: StateDep) -> Response:
    _svc(session, state).cancel_flow(flow_id)
    return Response(status_code=204)


@router.post("/connections/{connection_id}/check", response_model=ConnectionOut)
def check_connection(connection_id: str, session: SessionDep, state: StateDep) -> ConnectionOut:
    conn = _svc(session, state).check(connection_id)
    session.flush()
    return ConnectionOut.model_validate(conn)


@router.post("/connections/{connection_id}/discover", response_model=DiscoveryOut)
def discover(connection_id: str, session: SessionDep, state: StateDep) -> DiscoveryOut:
    r = _svc(session, state).discover(connection_id)
    return DiscoveryOut(
        accessible=r.accessible,
        accounts_total=r.accounts_total,
        new_accounts=r.new_accounts,
        removed_paths=r.removed_paths,
        failed=[DiscoveryFailureOut(customer_id=c, error_code=e) for c, e in r.failed],
        operations_used=r.operations_used,
    )


@router.delete("/connections/{connection_id}", response_model=RemoveOut)
def remove_connection(connection_id: str, session: SessionDep, state: StateDep) -> RemoveOut:
    return RemoveOut(revoked=_svc(session, state).remove(connection_id))


@router.get("/ads-accounts", response_model=list[AdsAccountOut])
def list_ads_accounts(session: SessionDep) -> list[AdsAccountOut]:
    accounts = session.scalars(
        select(GoogleAdsAccount)
        .options(selectinload(GoogleAdsAccount.access).selectinload(AccountAccess.connection))
        .order_by(GoogleAdsAccount.descriptive_name, GoogleAdsAccount.customer_id)
    )
    return [
        AdsAccountOut(
            id=a.id,
            customer_id=a.customer_id,
            descriptive_name=a.descriptive_name,
            currency_code=a.currency_code,
            time_zone=a.time_zone,
            is_manager=a.is_manager,
            is_test_account=a.is_test_account,
            status=a.status,
            last_synced_at=a.last_synced_at,
            access=[
                AccessPathOut(
                    connection_id=p.connection_id,
                    connection_email=p.connection.email,
                    login_customer_id=p.login_customer_id,
                    hidden=p.hidden,
                    last_verified_at=p.last_verified_at,
                )
                for p in a.access
            ],
        )
        for a in accounts
    ]
