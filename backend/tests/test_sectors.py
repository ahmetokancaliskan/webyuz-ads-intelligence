"""Sector profiles: built-ins, overrides, and their effect on audit rules and the AI payload."""

from __future__ import annotations

import json

from fastapi.testclient import TestClient

from tests.google_harness import Harness
from tests.test_audit import by_rule, run
from tests.test_sync import TODAY, ready, sync_tree
from webyuz_backend.integrations.google_ads.gateway import MetricValues, SearchTermDayRow
from webyuz_backend.sectors import BUILTIN, SectorDefinition, contains_phrase


def term(text: str, clicks: int = 6, conv: float = 0.0) -> SearchTermDayRow:
    return SearchTermDayRow(
        "11", "101", text, "NONE", TODAY, MetricValues(60, clicks, 30_000_000, conv, 0.0)
    )


def dental_account(h: Harness, terms: list[SearchTermDayRow]) -> str:
    ids = ready(h)
    acc = ids["2222222222"]
    tree = sync_tree()
    tree["term_days"]["2222222222"].extend(terms)
    h.tree.update({"term_days": tree["term_days"]})
    h.client.post("/api/v1/sync", json={"account_ids": [acc]})
    r = h.client.post(
        "/api/v1/clients",
        json={"name": "Gülüş", "sector_code": "dental_clinic", "profile": {"ads_account_id": acc}},
    )
    assert r.status_code == 201, r.text
    return acc


def test_every_seeded_sector_has_a_profile(client: TestClient) -> None:
    sectors = client.get("/api/v1/sectors").json()
    assert len(sectors) == len(BUILTIN)
    for s in sectors:
        assert s["profile"] is not None, s["code"]
        assert s["profile"]["primary_kpi"] in {"calls", "leads", "bookings", "sales"}
    # Starter negatives never contain words that sell the sector's own service.
    assert all("randevu" not in n for d in BUILTIN.values() for n in d.negative_ideas)


def test_phrase_matching_is_whole_word_and_accent_insensitive() -> None:
    phrases = ("diş hekimliği fakültesi",)
    assert contains_phrase("DIS HEKIMLIGI FAKULTESI puanlar", phrases) == "dis hekimligi fakultesi"
    assert contains_phrase("diş hekimliği fakülteside", phrases) is None


def test_custom_definition_overrides_and_broken_one_falls_back(h: Harness) -> None:
    from sqlalchemy.orm import Session

    from webyuz_backend.db.models import SectorProfile
    from webyuz_backend.sectors import definition_for

    state = h.client.app.state.webyuz  # type: ignore[attr-defined]
    with Session(state.engine) as s:
        row = s.get(SectorProfile, "florist")
        assert row is not None
        row.definition = SectorDefinition(
            primary_kpi="calls", local_service=True, phone_first=True
        ).model_dump()
        s.flush()
        custom = definition_for(s, "florist")
        assert custom is not None
        assert custom.primary_kpi == "calls"
        row.definition = {"primary_kpi": "nonsense"}
        s.flush()
        assert definition_for(s, "florist") == BUILTIN["florist"]
        assert definition_for(s, None) is None
        s.rollback()


def test_sector_profile_refines_search_term_rules(h: Harness) -> None:
    acc = dental_account(
        h,
        [
            term("diş hekimliği fakültesi taban puanları"),
            term("ücretsiz muayene diş"),  # a real offer in dental clinics
            term("bedava diş teli"),
            term("diş hekimliği fakültesi hastanesi", conv=1.0),  # converted: protected
        ],
    )
    rules = by_rule(run(h, acc))
    st8 = [f["entity_label"] for f in rules.get("ST-008", [])]
    assert st8 == ["diş hekimliği fakültesi taban puanları"]
    assert rules["ST-008"][0]["evidence"]["sector"] == "dental_clinic"
    st2 = [f["entity_label"] for f in rules.get("ST-002", [])]
    assert "bedava diş teli" in st2
    assert "ücretsiz muayene diş" not in st2
    # A local-service sector makes interest-based location targeting high severity.
    assert all(f["severity"] == "high" for f in rules.get("CMP-005", []))


def test_no_sector_means_no_sector_rule(h: Harness) -> None:
    ids = ready(h)
    acc = ids["2222222222"]
    tree = sync_tree()
    tree["term_days"]["2222222222"].append(term("diş hekimliği fakültesi taban puanları"))
    h.tree.update({"term_days": tree["term_days"]})
    h.client.post("/api/v1/sync", json={"account_ids": [acc]})
    assert "ST-008" not in by_rule(run(h, acc))


def test_ai_payload_carries_sector_hints(h: Harness) -> None:
    acc = dental_account(h, [])
    run(h, acc)
    p = h.client.get(f"/api/v1/ai/preview/{acc}").json()
    data = json.loads(p["user"].split("<account_data>")[1].split("</account_data>")[0])
    prof = data["business"]["sector_profile"]
    assert prof["primary_kpi"] == "bookings"
    assert prof["local_service"] is True
    assert "fakültesi" in prof["negative_ideas"]
