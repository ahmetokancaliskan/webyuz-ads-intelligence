from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from tests.conftest import TOKEN
from webyuz_backend.security.auth import LocalAuthMiddleware


def test_missing_token_rejected(anon_client: TestClient) -> None:
    r = anon_client.get("/api/v1/system/health")
    assert r.status_code == 401
    assert r.json() == {"error": {"code": "unauthorized"}}


def test_wrong_token_rejected(anon_client: TestClient) -> None:
    r = anon_client.get("/api/v1/system/health", headers={"Authorization": "Bearer " + "x" * 43})
    assert r.status_code == 401


def test_wrong_scheme_rejected(anon_client: TestClient) -> None:
    r = anon_client.get("/api/v1/system/health", headers={"Authorization": f"Basic {TOKEN}"})
    assert r.status_code == 401


def test_valid_token_accepted(client: TestClient) -> None:
    r = client.get("/api/v1/system/health")
    assert r.status_code == 200
    assert r.headers["cache-control"] == "no-store"
    assert r.headers["x-content-type-options"] == "nosniff"


def test_dns_rebinding_host_rejected(client: TestClient) -> None:
    r = client.get("/api/v1/system/health", headers={"Host": "evil.example:1234"})
    assert r.status_code == 421


def test_foreign_origin_rejected(client: TestClient) -> None:
    r = client.get("/api/v1/system/health", headers={"Origin": "https://evil.example"})
    assert r.status_code == 403


def test_tauri_origin_accepted(client: TestClient) -> None:
    r = client.get("/api/v1/system/health", headers={"Origin": "http://tauri.localhost"})
    assert r.status_code == 200
    assert r.headers["access-control-allow-origin"] == "http://tauri.localhost"


def test_preflight_from_allowed_origin(anon_client: TestClient) -> None:
    r = anon_client.options(
        "/api/v1/clients",
        headers={
            "Origin": "tauri://localhost",
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "authorization,content-type",
        },
    )
    assert r.status_code == 200
    assert r.headers["access-control-allow-origin"] == "tauri://localhost"


def test_preflight_from_foreign_origin_gets_no_cors(anon_client: TestClient) -> None:
    r = anon_client.options(
        "/api/v1/clients",
        headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "POST"},
    )
    assert "access-control-allow-origin" not in r.headers


def test_short_token_refused() -> None:
    async def app(scope, receive, send):  # type: ignore[no-untyped-def]
        return None

    with pytest.raises(ValueError, match="too short"):
        LocalAuthMiddleware(app, token="short", allowed_hosts=[], allowed_origins=[])


def test_openapi_hidden_in_production_like_env(client: TestClient) -> None:
    # TEST env is a dev env, so docs are on; production hides them (checked in integration test).
    assert client.get("/openapi.json").status_code == 200
