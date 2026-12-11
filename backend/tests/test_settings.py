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
        "autopilot_account_ids": [],
        "autopilot_rules": [],
        "autopilot_daily_limit": 5,
    }


def test_patch_persists(client: TestClient) -> None:
    r = client.patch("/api/v1/settings", json={"theme": "dark", "language": "en"})
    assert r.status_code == 200
    assert r.json()["theme"] == "dark"
    assert client.get("/api/v1/settings").json()["language"] == "en"


def test_autopilot_settings_are_empty_by_default_and_validated(client: TestClient) -> None:
    s = client.get("/api/v1/settings").json()
    assert (s["autopilot_account_ids"], s["autopilot_rules"], s["autopilot_daily_limit"]) == (
        [],
        [],
        5,
    )
    # Only exact-negative rules can be delegated; keyword pauses (KW-001) cannot.
    assert client.patch("/api/v1/settings", json={"autopilot_rules": ["KW-001"]}).status_code == 422
    assert client.patch("/api/v1/settings", json={"autopilot_daily_limit": 21}).status_code == 422
    r = client.patch("/api/v1/settings", json={"autopilot_rules": ["ST-001", "ST-001", "ST-006"]})
    assert r.json()["autopilot_rules"] == ["ST-001", "ST-006"]
    r = client.patch("/api/v1/settings", json={"operating_mode": "autopilot"})
    assert r.json()["operating_mode"] == "autopilot"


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
