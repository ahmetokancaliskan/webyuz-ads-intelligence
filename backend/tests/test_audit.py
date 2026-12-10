"""Audit engine: rules over synced (fake) data, scoring, decisions that survive re-runs."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from tests.google_harness import Harness
from tests.test_sync import TODAY, day, ready, sync_tree
from webyuz_backend.audit import lexicon
from webyuz_backend.audit.model import REGISTRY, Finding
from webyuz_backend.audit.scoring import score
from webyuz_backend.db.models import SyncJob
from webyuz_backend.integrations.google_ads.gateway import (
    CampaignDayRow,
    CampaignRow,
    LocationDayRow,
    MetricValues,
    SearchTermDayRow,
    SegmentDayRow,
)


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
    assert all(r[:2] in {"KW", "ST", "CM", "AD", "CN", "BU", "DT", "LO", "TE"} for r in REGISTRY)


def test_audit_finds_real_problems_and_explains_them(h: Harness) -> None:
    job = SearchTermDayRow("11", "101", "diş hekimi iş ilanı", "NONE", TODAY, mv(40, 5, 20.0, 0))
    tree = sync_tree()
    tree["term_days"]["2222222222"].append(job)
    acc = synced(h, {"term_days": tree["term_days"]})
    body = run(h, acc)
    rules = by_rule(body)
    assert body["health_score"] is not None
    assert body["coverage"] == 1.0
    assert body["category_scores"]["LOC"] == 100  # location data synced, nothing wrong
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


def _extended_tree() -> dict[str, Any]:
    days = [
        CampaignDayRow(
            "11", TODAY - timedelta(days=n), 1000, 50, 100_000_000, 2, 0.0, 2, 0.5, 0.3, 0.45
        )
        for n in range(30)
    ]
    d = TODAY - timedelta(days=1)
    return {
        "campaigns": {
            "2222222222": [
                CampaignRow(
                    "11",
                    "Diş Implant Arama",
                    "ENABLED",
                    "ELIGIBLE",
                    "SEARCH",
                    "MAXIMIZE_CONVERSIONS",
                    500_000_000,
                    None,
                    None,
                    True,
                    True,
                    True,
                    "PRESENCE_OR_INTEREST",
                    False,
                )
            ]
        },
        "metrics": {"2222222222": days},
        "segment_days": {
            "2222222222": [
                SegmentDayRow(d, 10, "MOBILE", mv(900, 60, 600.0, 6)),
                SegmentDayRow(d, 11, "DESKTOP", mv(900, 60, 200.0, 6)),
                SegmentDayRow(d, 12, "TABLET", mv(200, 12, 80.0, 0)),
                SegmentDayRow(d, 3, "MOBILE", mv(400, 40, 300.0, 0)),
            ]
        },
        "location_days": {
            "2222222222": [
                LocationDayRow("user_location", d, "2792", "targeted", mv(4000, 160, 800.0, 6)),
                LocationDayRow("user_location", d, "2276", "not_targeted", mv(900, 40, 200.0, 0)),
                LocationDayRow("geographic", d, "2792", "LOCATION_OF_PRESENCE", mv(1, 160, 700, 6)),
                LocationDayRow("geographic", d, "2792", "AREA_OF_INTEREST", mv(1, 40, 300.0, 0)),
            ]
        },
    }


def test_settings_share_device_hour_and_location_rules(h: Harness) -> None:
    acc = synced(h, _extended_tree())
    hours = {k: [{"open": "09:00", "close": "18:00"}] for k in ("mon", "tue", "wed", "thu", "fri")}
    hours |= {
        "sat": [{"open": "09:00", "close": "18:00"}],
        "sun": [{"open": "09:00", "close": "18:00"}],
    }
    r = h.client.post(
        "/api/v1/clients",
        json={
            "name": "Diş Kliniği",
            "profile": {"ads_account_id": acc, "target_city": "İstanbul", "business_hours": hours},
        },
    )
    assert r.status_code == 201, r.text
    body = run(h, acc)
    rules = by_rule(body)
    assert body["coverage"] == 1.0
    assert rules["CMP-001"][0]["evidence"]["budget_lost"] == 0.3
    assert rules["CMP-002"][0]["evidence"]["rank_lost"] == 0.45
    assert "CMP-004" in rules
    assert rules["CMP-005"][0]["severity"] == "high"  # the client serves a defined area
    assert "TEC-001" in rules
    assert rules["LOC-001"][0]["evidence"]["share"] == 0.2
    assert rules["LOC-005"][0]["evidence"]["share"] == 0.3
    assert rules["DT-001"][0]["evidence"]["cpa_micros"] == 150_000_000  # 900 TL / 6
    assert "DT-002" in rules
    assert [f["entity_label"] for f in rules["DT-003"]] == ["03:00–04:00", "10:00–11:00"]
    assert rules["DT-006"][0]["evidence"]["cost_micros"] == 300_000_000
    assert rules["DT-001"][0]["category"] == "BUD"


def test_new_rules_wait_for_a_sync_that_reads_their_data(h: Harness) -> None:
    acc = synced(h, _extended_tree())
    with h.client.app.state.webyuz.session_factory() as s:  # type: ignore[attr-defined]
        for job in s.query(SyncJob).all():
            job.data_version = 1  # as if synced before the upgrade
        s.commit()
    body = run(h, acc)
    skipped = {x["rule_id"] for x in body["skipped_rules"]}
    assert {"CMP-001", "CMP-004", "TEC-001", "LOC-001", "DT-003"} <= skipped
    assert not {"CMP-001", "TEC-001", "LOC-001"} & set(by_rule(body))
    assert body["category_scores"]["LOC"] is None


def test_profile_links_one_client_per_account(h: Harness) -> None:
    ids = ready(h)
    acc = ids["2222222222"]
    ok = h.client.post("/api/v1/clients", json={"name": "A", "profile": {"ads_account_id": acc}})
    assert ok.status_code == 201
    dup = h.client.post("/api/v1/clients", json={"name": "B", "profile": {"ads_account_id": acc}})
    assert dup.status_code == 409
    assert dup.json()["error"]["code"] == "account_already_linked"
    mcc = h.client.post(
        "/api/v1/clients", json={"name": "C", "profile": {"ads_account_id": ids["1111111111"]}}
    )
    assert mcc.json()["error"]["code"] == "manager_account"


def test_findings_inbox_spans_accounts_and_respects_decisions(h: Harness) -> None:
    acc = synced(h, _extended_tree())
    body = run(h, acc)
    first = body["findings"][0]
    h.client.put(
        "/api/v1/audit/findings/state",
        json={"account_id": acc, "fingerprint": first["fingerprint"], "status": "rejected"},
    )
    inbox = h.client.get("/api/v1/audit/findings").json()
    assert inbox["accounts_audited"] == 1
    assert inbox["total"] == len(body["findings"]) - 1
    item = inbox["items"][0]
    assert (item["account_name"], item["currency_code"]) == ("Diş Kliniği", "TRY")
    order = {"critical": 0, "high": 1, "medium": 2, "low": 3, "info": 4}
    sev = [order[i["finding"]["severity"]] for i in inbox["items"]]
    assert sev == sorted(sev)
    rejected = h.client.get("/api/v1/audit/findings", params={"status": "rejected"}).json()
    assert [i["finding"]["fingerprint"] for i in rejected["items"]] == [first["fingerprint"]]


def test_budget_pacing_uses_linked_client_budget_in_account_currency(h: Harness) -> None:
    acc = synced(h, _extended_tree())
    h.client.post(
        "/api/v1/clients",
        json={
            "name": "Diş Kliniği",
            "profile": {
                "ads_account_id": acc,
                "monthly_budget_micros": 2_000_000_000,
                "budget_currency": "TRY",
            },
        },
    )
    rows = h.client.get("/api/v1/reports/budget").json()["accounts"]
    b = next(r for r in rows if r["account_id"] == acc)
    assert b["client_name"] == "Diş Kliniği"
    assert b["daily_budget_micros"] == 500_000_000
    assert b["monthly_budget_micros"] == 2_000_000_000
    assert b["limited_campaigns"][0]["budget_lost"] == 0.3
    if TODAY.day <= 30:  # the 30-day sync window reaches the 1st of the month
        assert b["month_covered"] is True
        assert b["mtd_cost_micros"] == 100_000_000 * TODAY.day
    if b["projected_micros"] is not None:
        assert b["pacing"] == b["projected_micros"] / 2_000_000_000


def test_budget_never_compares_other_currencies(h: Harness) -> None:
    acc = synced(h, _extended_tree())
    h.client.post(
        "/api/v1/clients",
        json={
            "name": "X",
            "profile": {
                "ads_account_id": acc,
                "monthly_budget_micros": 1,
                "budget_currency": "EUR",
            },
        },
    )
    b = h.client.get("/api/v1/reports/budget").json()["accounts"][0]
    assert b["budget_currency_mismatch"] is True
    assert b["monthly_budget_micros"] is None
    assert b["pacing"] is None
