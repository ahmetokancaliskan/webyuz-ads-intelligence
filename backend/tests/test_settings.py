from __future__ import annotations

from fastapi.testclient import TestClient


def test_defaults(client: TestClient) -> None:
    r = client.get("/api/v1/settings")
    assert r.status_code == 200
    assert r.json() == {
        "language": "tr",
        "theme": "system",
        "operating_mode": "audit",
        "table_density": "compact",
        "ads_daily_operation_budget": 2000,
        "sync_backfill_days": 30,
        "auto_sync_enabled": False,
        "auto_sync_interval_hours": 24,
        "ai_enabled": False,
        "ai_monthly_budget_usd": 10,
    }


def test_patch_persists(client: TestClient) -> None:
    r = client.patch("/api/v1/settings", json={"theme": "dark", "language": "en"})
    assert r.status_code == 200
    assert r.json()["theme"] == "dark"
    assert client.get("/api/v1/settings").json()["language"] == "en"


def test_autopilot_mode_not_available(client: TestClient) -> None:
    r = client.patch("/api/v1/settings", json={"operating_mode": "autopilot"})
    assert r.status_code == 422
    assert client.get("/api/v1/settings").json()["operating_mode"] == "audit"


def test_assistant_mode_can_be_enabled_and_is_audited(client: TestClient) -> None:
    r = client.patch("/api/v1/settings", json={"operating_mode": "assistant"})
    assert r.status_code == 200
    assert r.json()["operating_mode"] == "assistant"
    log = client.get("/api/v1/maintenance/audit-log").json()
    assert any(e["action"] == "settings.update" for e in log)


def test_unknown_field_rejected(client: TestClient) -> None:
    assert client.patch("/api/v1/settings", json={"evil": 1}).status_code == 422


def test_settings_change_is_audited(client: TestClient) -> None:
    client.patch("/api/v1/settings", json={"theme": "light"})
    log = client.get("/api/v1/maintenance/audit-log").json()
    assert any(e["action"] == "settings.update" for e in log)
