from __future__ import annotations

import secrets
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from webyuz_backend.app import bootstrap_database, create_app
from webyuz_backend.config import Environment, Settings
from webyuz_backend.vault.store import InMemorySecretStore

TOKEN = secrets.token_urlsafe(32)


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(data_dir=tmp_path / "data", environment=Environment.TEST)


@pytest.fixture
def store() -> InMemorySecretStore:
    return InMemorySecretStore()


@pytest.fixture
def client(settings: Settings, store: InMemorySecretStore) -> Iterator[TestClient]:
    engine = bootstrap_database(settings)
    app = create_app(settings, token=TOKEN, port=0, engine=engine, secret_store=store)
    with TestClient(app, headers={"Authorization": f"Bearer {TOKEN}"}) as c:
        yield c
    engine.dispose()


@pytest.fixture
def anon_client(settings: Settings, store: InMemorySecretStore) -> Iterator[TestClient]:
    engine = bootstrap_database(settings)
    app = create_app(settings, token=TOKEN, port=0, engine=engine, secret_store=store)
    with TestClient(app) as c:
        yield c
    engine.dispose()


# Imported last: the harness uses TOKEN from this module.
from tests.google_harness import h  # noqa: E402, F401  (shared fixture)
from tests.test_meta_ads import mclient, meta  # noqa: E402, F401  (shared Meta fixtures)
