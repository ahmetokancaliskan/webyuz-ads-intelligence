from __future__ import annotations

from fastapi.testclient import TestClient

from tests.conftest import TOKEN
from webyuz_backend.app import bootstrap_database, create_app
from webyuz_backend.config import Settings
from webyuz_backend.vault.store import InMemorySecretStore


def test_backup_and_list(client: TestClient) -> None:
    r = client.post("/api/v1/maintenance/backups")
    assert r.status_code == 201
    name = r.json()["name"]
    assert [b["name"] for b in client.get("/api/v1/maintenance/backups").json()] == [name]


def test_integrity(client: TestClient) -> None:
    r = client.get("/api/v1/maintenance/integrity").json()
    assert r == {"ok": True, "integrity": ["ok"], "foreign_key_violations": 0}


def test_restore_rejects_traversal(client: TestClient) -> None:
    for name in ("../webyuz.db", "..%2Fwebyuz.db", "webyuz-20260101T000000Z.db"):
        r = client.post(f"/api/v1/maintenance/backups/{name}/restore")
        assert r.status_code in (404, 422), name


def test_staged_restore_applied_on_next_start(settings: Settings) -> None:
    store = InMemorySecretStore()
    engine = bootstrap_database(settings)
    app = create_app(settings, token=TOKEN, port=0, engine=engine, secret_store=store)
    with TestClient(app, headers={"Authorization": f"Bearer {TOKEN}"}) as c:
        c.post("/api/v1/clients", json={"name": "Yedekten Önce"})
        backup = c.post("/api/v1/maintenance/backups").json()["name"]
        c.post("/api/v1/clients", json={"name": "Yedekten Sonra"})
        assert c.post(f"/api/v1/maintenance/backups/{backup}/restore").status_code == 202
    engine.dispose()

    engine = bootstrap_database(settings)  # simulates app restart
    app = create_app(settings, token=TOKEN, port=0, engine=engine, secret_store=store)
    with TestClient(app, headers={"Authorization": f"Bearer {TOKEN}"}) as c:
        names = [i["name"] for i in c.get("/api/v1/clients").json()["items"]]
        assert names == ["Yedekten Önce"]
        backups = [b["name"] for b in c.get("/api/v1/maintenance/backups").json()]
        assert any(b.endswith("-pre_restore.db") for b in backups)
    engine.dispose()
