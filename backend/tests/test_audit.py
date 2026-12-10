"""Audit engine: rules over synced (fake) data, scoring, decisions that survive re-runs."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from tests.google_harness import Harness
from tests.test_sync import TODAY, day, ready, sync_tree
from webyuz_backend.audit import lexicon
from webyuz_backend.audit.model import REGISTRY, Finding
from webyuz_backend.audit.scoring import score
from webyuz_backend.integrations.google_ads.gateway import MetricValues, SearchTermDayRow


def mv(impr: int, clicks: int, cost_tl: float, conv: float) -> MetricValues:
    return MetricValues(impr, clicks, round(cost_tl * 1_000_000), conv, 0.0)


def synced(h: Harness, tree: dict[str, Any] | None = None) -> str:
    ids = ready(h)
    if tree is not None:
        h.tree.update(tree)
    acc = ids["2222222222"]
    h.client.post("/api/v1/sync", json={"account_ids": [acc]})
    return acc


def run(h: Harness, acc: str) -> dict[str, Any]:
    r = h.client.post("/api/v1/audit/run", json={"account_id": acc})
    assert r.status_code == 200, r.text
    body: dict[str, Any] = r.json()
    return body


def by_rule(body: dict[str, Any]) -> dict[str, list[dict[str, Any]]]:
    out: dict[str, list[dict[str, Any]]] = {}
    for f in body["findings"]:
        out.setdefault(f["rule_id"], []).append(f)
    return out


def test_lexicon_matches_whole_turkish_words() -> None:
    assert lexicon.match("job", "Diş Hekimi İŞ İLANI İstanbul") == "is ilani"
    assert lexicon.match("free", "ÜCRETSİZ muayene") == "ucretsiz"
    assert lexicon.match("job", "kariyerist kitap") is None  # not a whole word
    assert lexicon.match("cta", "Hemen Randevu Alın") == "hemen"


def test_scoring_caps_critical_and_needs_coverage() -> None:
    f = Finding("CNV-001", "account", "a", "A", "critical", 1.0, category="CNV")
    s = score([f], {"CNV", "KW", "ST", "CMP", "BUD", "AD"})
    assert s.categories["CNV"] == 40  # a critical finding caps its category
    assert s.categories["LOC"] is None  # no rules → not scored, not zero
    assert s.overall is not None
    assert s.coverage == 0.9
    thin = score([], {"CNV"})
    assert thin.overall is None  # 20 % of the weight is not enough for a score


def test_rule_registry_ids_are_catalog_ids() -> None:
    assert len(REGISTRY) >= 30
    assert all(r[:2] in {"KW", "ST", "CM", "AD", "CN", "BU"} for r in REGISTRY)


def test_audit_finds_real_problems_and_explains_them(h: Harness) -> None:
    job = SearchTermDayRow("11", "101", "diş hekimi iş ilanı", "NONE", TODAY, mv(40, 5, 20.0, 0))
    tree = sync_tree()
    tree["term_days"]["2222222222"].append(job)
    acc = synced(h, {"term_days": tree["term_days"]})
    body = run(h, acc)
    rules = by_rule(body)
    assert body["health_score"] is not None
    assert body["coverage"] == 0.9
    assert body["category_scores"]["LOC"] is None
    # Search terms
    assert rules["ST-001"][0]["entity_label"] == "diş hekimi iş ilanı"
    assert rules["ST-001"][0]["evidence"]["matched"] == "is ilani"
    assert rules["ST-001"][0]["impact_high_micros"] == 20_000_000
    assert [f["entity_label"] for f in rules["ST-007"]] == ["DİŞ İMPLANTI FİYAT"]
    assert "ücretsiz implant" not in {
        f["entity_label"] for f in rules.get("ST-002", [])
    }  # excluded
    # Ads
    assert {f["rule_id"] for f in body["findings"]} >= {"AD-002", "AD-003", "AD-004", "AD-015"}
    # Conversions and campaigns
    assert rules["CNV-004"][0]["evidence"]["actions"] == 2
    assert "CNV-001" not in rules
    assert "CMP-007" not in rules
    assert rules["CMP-008"][0]["entity_label"] == "Diş Implant Arama"
    # Ordered by severity
    sev = [f["severity"] for f in body["findings"]]
    order = ["critical", "high", "medium", "low", "info"]
    assert sev == sorted(sev, key=order.index)


def test_converting_terms_are_never_proposed_as_negatives(h: Harness) -> None:
    tree = sync_tree()
    tree["term_days"]["2222222222"].append(
        SearchTermDayRow("11", "101", "ücretsiz muayene", "NONE", TODAY, mv(40, 8, 30.0, 1))
    )
    acc = synced(h, {"term_days": tree["term_days"]})
    rules = by_rule(run(h, acc))
    assert "ST-002" not in rules
    assert rules["ST-009"][0]["entity_label"] == "ücretsiz muayene"


def test_decisions_survive_reruns_and_rejections_leave_the_score(h: Harness) -> None:
    acc = synced(h)
    first = run(h, acc)
    target = next(f for f in first["findings"] if f["rule_id"] == "CNV-004")
    r = h.client.put(
        "/api/v1/audit/findings/state",
        json={"account_id": acc, "fingerprint": target["fingerprint"], "status": "rejected"},
    )
    assert r.status_code == 204
    second = run(h, acc)
    again = next(f for f in second["findings"] if f["fingerprint"] == target["fingerprint"])
    assert again["state"] == "rejected"
    assert second["category_scores"]["CNV"] > first["category_scores"]["CNV"]
    latest = h.client.get("/api/v1/audit/latest", params={"account_id": acc}).json()
    assert latest["id"] == second["id"]
    # Snooze needs a duration; clearing removes the decision.
    bad = h.client.put(
        "/api/v1/audit/findings/state",
        json={"account_id": acc, "fingerprint": target["fingerprint"], "status": "snoozed"},
    )
    assert bad.json()["error"]["code"] == "snooze_days_required"
    h.client.put(
        "/api/v1/audit/findings/state",
        json={"account_id": acc, "fingerprint": target["fingerprint"], "status": None},
    )
    assert run(h, acc)["category_scores"]["CNV"] == first["category_scores"]["CNV"]


def test_no_audit_without_synced_data(h: Harness) -> None:
    ids = ready(h)
    r = h.client.post("/api/v1/audit/run", json={"account_id": ids["2222222222"]})
    assert r.status_code == 409
    assert r.json()["error"]["code"] == "not_synced"
    mcc = h.client.post("/api/v1/audit/run", json={"account_id": ids["1111111111"]})
    assert mcc.json()["error"]["code"] == "manager_account"
    assert (
        h.client.get("/api/v1/audit/latest", params={"account_id": ids["2222222222"]}).json()
        is None
    )


def test_daily_spend_spike_is_flagged(h: Harness) -> None:
    steady = [
        day("11", TODAY - timedelta(days=n), impr=1000, clicks=50, cost_tl=100.0, conv=2, value=0)
        for n in range(2, 30)
    ]
    spike = day(
        "11", TODAY - timedelta(days=1), impr=3000, clicks=150, cost_tl=900.0, conv=1, value=0
    )
    acc = synced(h, {"metrics": {"2222222222": [*steady, spike]}})
    rules = by_rule(run(h, acc))
    assert rules["BUD-003"][0]["evidence"]["cost_micros"] == 900_000_000
    assert rules["BUD-003"][0]["evidence"]["median_micros"] == 100_000_000
