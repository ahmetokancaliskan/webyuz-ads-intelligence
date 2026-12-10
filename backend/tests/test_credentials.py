from __future__ import annotations

import logging

import pytest
from fastapi.testclient import TestClient

from tests.conftest import TOKEN
from webyuz_backend.app import bootstrap_database, create_app
from webyuz_backend.config import Settings
from webyuz_backend.vault.store import InMemorySecretStore

DEV_TOKEN = "AbCdEfGhIjKlMnOpQrStUv"  # format-valid fake
CLIENT_ID = "123456789012-abcdefghijklmnopqrstuvwxyz012345.apps.googleusercontent.com"


def test_overview_initially_empty(client: TestClient) -> None:
    r = client.get("/api/v1/credentials").json()
    assert r["secure_store_available"] is True
    assert all(not i["configured"] for i in r["items"])


def test_set_and_never_returned(
    client: TestClient,
    store: InMemorySecretStore,
    settings: Settings,
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.DEBUG)
    r = client.put("/api/v1/credentials/google_ads_developer_token", json={"value": DEV_TOKEN})
    assert r.status_code == 204
    overview = client.get("/api/v1/credentials")
    assert DEV_TOKEN not in overview.text
    item = next(i for i in overview.json()["items"] if i["kind"] == "google_ads_developer_token")
    assert item["configured"] is True
    # value lives in the vault ...
    assert store.get("WebYuzAdsIntelligence", "global:google_ads_developer_token") == DEV_TOKEN
    # ... and nowhere in the database file or logs
    for f in settings.data_dir.glob("webyuz.db*"):
        assert DEV_TOKEN.encode() not in f.read_bytes()
    assert DEV_TOKEN not in caplog.text


def test_invalid_format_rejected(client: TestClient) -> None:
    r = client.put("/api/v1/credentials/google_oauth_client_id", json={"value": "not-a-client-id"})
    assert r.status_code == 400
    assert r.json()["error"]["code"] == "invalid_credential_format"


def test_validation_error_does_not_echo_secret(client: TestClient) -> None:
    secret = "GOCSPX-" + "s" * 30
    r = client.put(
        "/api/v1/credentials/google_oauth_client_secret", json={"value": secret, "extra": secret}
    )
    assert r.status_code == 422
    assert secret not in r.text


def test_unknown_kind_404_or_422(client: TestClient) -> None:
    r = client.put("/api/v1/credentials/aws_root_key", json={"value": "x" * 20})
    assert r.status_code == 422


def test_delete(client: TestClient, store: InMemorySecretStore) -> None:
    client.put("/api/v1/credentials/google_oauth_client_id", json={"value": CLIENT_ID})
    assert client.delete("/api/v1/credentials/google_oauth_client_id").status_code == 204
    assert store.get("WebYuzAdsIntelligence", "global:google_oauth_client_id") is None
    items = client.get("/api/v1/credentials").json()["items"]
    assert not next(i for i in items if i["kind"] == "google_oauth_client_id")["configured"]


def test_vault_unavailable_fails_closed(settings: Settings) -> None:
    engine = bootstrap_database(settings)
    app = create_app(settings, token=TOKEN, port=0, engine=engine, secret_store=None)
    with TestClient(app, headers={"Authorization": f"Bearer {TOKEN}"}) as c:
        assert c.get("/api/v1/credentials").json()["secure_store_available"] is False
        r = c.put("/api/v1/credentials/google_ads_developer_token", json={"value": DEV_TOKEN})
        assert r.status_code == 503
        assert r.json()["error"]["code"] == "secure_store_unavailable"
    engine.dispose()
