from __future__ import annotations

import sys

from fastapi import APIRouter
from pydantic import BaseModel

from webyuz_backend import __version__
from webyuz_backend.api.deps import StateDep
from webyuz_backend.db import migrate

router = APIRouter(prefix="/system", tags=["system"])


class SystemInfo(BaseModel):
    version: str
    environment: str
    python: str
    platform: str
    schema_revision: str | None
    schema_head: str | None
    secure_store_available: bool
    secure_store_backend: str | None
    secure_store_error: str | None
    data_dir: str


@router.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@router.get("/info", response_model=SystemInfo)
def info(state: StateDep) -> SystemInfo:
    store = state.secret_store
    return SystemInfo(
        version=__version__,
        environment=state.settings.environment.value,
        python=sys.version.split()[0],
        platform=sys.platform,
        schema_revision=migrate.current_revision(state.engine),
        schema_head=migrate.head_revision(state.engine),
        secure_store_available=store is not None,
        secure_store_backend=store.backend_name if store else None,
        secure_store_error=state.secret_store_error,
        data_dir=str(state.settings.data_dir),
    )
