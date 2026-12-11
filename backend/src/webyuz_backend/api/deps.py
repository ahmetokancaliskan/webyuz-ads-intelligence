from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy import Engine
from sqlalchemy.orm import Session, sessionmaker

from webyuz_backend.ai.provider import ProviderFactory
from webyuz_backend.config import Settings
from webyuz_backend.integrations.google_auth.runtime import GoogleRuntime
from webyuz_backend.services.autopilot import AutopilotRunner
from webyuz_backend.services.meta_ads import GatewayFactory, MetaAutoSync
from webyuz_backend.services.scheduler import AutoSyncScheduler
from webyuz_backend.services.site_audit import SiteAuditWorker
from webyuz_backend.services.sync import SyncWorker
from webyuz_backend.vault.store import SecretStore


@dataclass(slots=True)
class AppState:
    settings: Settings
    engine: Engine
    session_factory: sessionmaker[Session]
    secret_store: SecretStore | None
    secret_store_error: str | None
    google: GoogleRuntime
    sync: SyncWorker
    scheduler: AutoSyncScheduler
    autopilot: AutopilotRunner
    ai_provider_factory: ProviderFactory
    site_audit: SiteAuditWorker
    meta_gateway_factory: GatewayFactory
    meta_auto_sync: MetaAutoSync


def get_state(request: Request) -> AppState:
    state: AppState = request.app.state.webyuz
    return state


def get_session(state: Annotated[AppState, Depends(get_state)]) -> Iterator[Session]:
    session = state.session_factory()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


StateDep = Annotated[AppState, Depends(get_state)]
SessionDep = Annotated[Session, Depends(get_session)]
