"""Measured performance baselines (not claims): see TESTING.md for recorded numbers."""

from __future__ import annotations

import time

from fastapi.testclient import TestClient

from webyuz_backend.db.models import Client, ClientProfile
from webyuz_backend.text import search_key


def test_client_list_and_search_with_1000_clients(client: TestClient) -> None:
    state = client.app.state.webyuz  # type: ignore[attr-defined]
    with state.session_factory() as s:
        for i in range(1000):
            name = f"Müşteri {i:04d} Çiçekçilik"
            s.add(Client(name=name, search_key=search_key(name), profile=ClientProfile()))
        s.commit()

    t0 = time.perf_counter()
    r = client.get("/api/v1/clients", params={"limit": 100})
    list_ms = (time.perf_counter() - t0) * 1000
    assert r.json()["total"] == 1000

    t0 = time.perf_counter()
    r = client.get("/api/v1/clients", params={"q": "cicekcilik 0999"})
    search_ms = (time.perf_counter() - t0) * 1000
    assert r.json()["total"] == 1

    print(f"\n[perf] list(100 of 1000)={list_ms:.1f}ms search={search_ms:.1f}ms")
    # Generous ceilings to catch regressions (N+1 queries etc.), not marketing numbers.
    assert list_ms < 1500
    assert search_ms < 500
