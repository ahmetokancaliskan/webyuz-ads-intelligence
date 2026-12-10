from __future__ import annotations

from fastapi.testclient import TestClient

BASE = "/api/v1/clients"


def _create(client: TestClient, **over: object) -> dict:  # type: ignore[type-arg]
    body: dict[str, object] = {"name": "Eğriçam Taksi", "sector_code": "taxi"}
    body.update(over)
    r = client.post(BASE, json=body)
    assert r.status_code == 201, r.text
    return r.json()  # type: ignore[no-any-return]


def test_create_full_profile(client: TestClient) -> None:
    c = _create(
        client,
        phone="0532 123 45 67",
        website="egricamtaksi.com",
        tags=["VIP", "Antalya"],
        profile={
            "target_city": "Antalya",
            "target_districts": ["Muratpaşa", "Konyaaltı"],
            "monthly_budget_micros": 15_000_000_000,
            "budget_currency": "TRY",
            "ga4_property_id": "123456789",
            "gtm_container_id": "GTM-ABC1234",
            "business_hours": {"mon": [{"open": "00:00", "close": "24:00"}]},
        },
    )
    assert c["phone"] == "+905321234567"
    assert c["website"] == "https://egricamtaksi.com"
    assert {t["name"] for t in c["tags"]} == {"VIP", "Antalya"}
    assert c["profile"]["target_districts"] == ["Muratpaşa", "Konyaaltı"]
    assert c["profile"]["monthly_budget_micros"] == 15_000_000_000


def test_turkish_search(client: TestClient) -> None:
    _create(client, name="Çiçekçi Şükrü", sector_code="florist")
    _create(client, name="Işık Kombi Servisi", sector_code="boiler_service")
    for q in ("cicekci", "ÇİÇEKÇİ", "şükrü"):
        r = client.get(BASE, params={"q": q}).json()
        assert [i["name"] for i in r["items"]] == ["Çiçekçi Şükrü"], q
    assert client.get(BASE, params={"q": "isik"}).json()["total"] == 1


def test_search_like_wildcards_are_literal(client: TestClient) -> None:
    _create(client, name="Alfa")
    assert client.get(BASE, params={"q": "%"}).json()["total"] == 0
    assert client.get(BASE, params={"q": "_"}).json()["total"] == 0


def test_filters_by_sector_and_tag(client: TestClient) -> None:
    _create(client, name="A", sector_code="taxi", tags=["öncelikli"])
    _create(client, name="B", sector_code="florist")
    assert client.get(BASE, params={"sector": "florist"}).json()["total"] == 1
    assert client.get(BASE, params={"tag": "öncelikli"}).json()["items"][0]["name"] == "A"


def test_validation(client: TestClient) -> None:
    for bad in (
        {"name": ""},
        {"name": "X", "phone": "12"},
        {"name": "X", "website": "javascript:alert(1)"},
        {"name": "X", "website": "https://user:pw@example.com"},
        {"name": "X", "profile": {"gtm_container_id": "ABC"}},
        {
            "name": "X",
            "profile": {"business_hours": {"mon": [{"open": "18:00", "close": "09:00"}]}},
        },
        {"name": "X", "profile": {"monthly_budget_micros": -1}},
        {"name": "X", "unexpected": True},
    ):
        assert client.post(BASE, json=bad).status_code == 422, bad


def test_unknown_sector(client: TestClient) -> None:
    r = client.post(BASE, json={"name": "X", "sector_code": "casino"})
    assert r.status_code == 400
    assert r.json()["error"]["code"] == "unknown_sector"


def test_update_archive_and_delete(client: TestClient) -> None:
    c = _create(client)
    r = client.patch(f"{BASE}/{c['id']}", json={"name": "Yeni Ad", "tags": ["x"]})
    assert r.status_code == 200
    assert r.json()["name"] == "Yeni Ad"
    assert client.get(BASE, params={"q": "yeni ad"}).json()["total"] == 1

    client.patch(f"{BASE}/{c['id']}", json={"archived": True})
    assert client.get(BASE).json()["total"] == 0
    assert client.get(BASE, params={"include_archived": True}).json()["total"] == 1

    assert client.delete(f"{BASE}/{c['id']}").status_code == 204
    assert client.get(f"{BASE}/{c['id']}").status_code == 404


def test_xss_payload_is_stored_as_inert_text(client: TestClient) -> None:
    c = _create(client, name="<img src=x onerror=alert(1)>")
    # Backend stores text verbatim (no HTML); the React UI renders it as text.
    assert c["name"] == "<img src=x onerror=alert(1)>"
    assert client.get(f"{BASE}/{c['id']}").headers["content-type"].startswith("application/json")


def test_sectors_and_tags_endpoints(client: TestClient) -> None:
    assert len(client.get("/api/v1/sectors").json()) == 19
    _create(client, tags=["t1"])
    assert [t["name"] for t in client.get("/api/v1/tags").json()] == ["t1"]
