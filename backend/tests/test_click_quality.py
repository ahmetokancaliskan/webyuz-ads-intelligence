"""Phase 8: invalid click stream and click quality analysis (ADR-028)."""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from tests.google_harness import Harness
from tests.test_sync import TODAY, camp, jobs, ready, session
from webyuz_backend.db.models import InvalidClickDailyMetric
from webyuz_backend.integrations.google_ads.client import INVALID_CLICKS_SELECT
from webyuz_backend.integrations.google_ads.gateway import (
    AdsError,
    CampaignRow,
    InvalidClickDayRow,
)
from webyuz_backend.services.click_quality import (
    CampaignQuality,
    Counts,
    DayPoint,
    _signals,
    ip_exclusion_level,
)

ACC = "2222222222"


def display_camp(cid: str, name: str) -> CampaignRow:
    return CampaignRow(
        cid,
        name,
        "ENABLED",
        "ELIGIBLE",
        "PERFORMANCE_MAX",
        "MAXIMIZE_CONVERSIONS",
        100_000_000,
        "2026-01-01 00:00:00",
        None,
        target_content_network=True,
    )


def invalid_rows() -> list[InvalidClickDayRow]:
    rows: list[InvalidClickDayRow] = []
    for i in range(14):
        d = TODAY - timedelta(days=i)
        rows.append(InvalidClickDayRow("11", d, 95, 5))  # 5 % baseline
        rows.append(InvalidClickDayRow("13", d, 30, 10))  # 25 % on the PMax campaign
    # A spike day on the search campaign: 40 % of 100.
    spike = TODAY - timedelta(days=3)
    rows = [r for r in rows if not (r.campaign_id == "11" and r.date == spike)]
    rows.append(InvalidClickDayRow("11", spike, 60, 40))
    # Google may return two rows for one campaign/day: merged.
    rows.append(InvalidClickDayRow("11", TODAY, 5, 0))
    return rows


def setup(h: Harness) -> str:
    ids = ready(h)
    h.tree["campaigns"][ACC] = [camp("11", "Arama"), display_camp("13", "PMax")]
    h.tree["invalid_days"] = {ACC: invalid_rows()}
    h.client.post("/api/v1/sync", json={"account_ids": [ids[ACC]]})
    return ids[ACC]


def quality(h: Harness, account_id: str, d1: date, d2: date) -> dict[str, Any]:
    r = h.client.get(
        "/api/v1/reports/click-quality",
        params={"account_id": account_id, "date_from": d1.isoformat(), "date_to": d2.isoformat()},
    )
    assert r.status_code == 200, r.text
    body: dict[str, Any] = r.json()
    return body


def test_query_reads_no_personal_data() -> None:
    assert "metrics.invalid_clicks" in INVALID_CLICKS_SELECT
    assert "click_view" not in INVALID_CLICKS_SELECT  # no gclid, no per-click rows


def test_sync_stores_invalid_clicks_and_report_explains_them(h: Harness) -> None:
    acc = setup(h)
    job = jobs(h)[0]
    assert job["status"] == "succeeded"
    assert job["operations_used"] == 13
    with session(h) as s:
        today = s.get(InvalidClickDailyMetric, (acc, "11", TODAY))
        assert (today.clicks, today.invalid_clicks) == (100, 5)

    body = quality(h, acc, TODAY - timedelta(days=13), TODAY)
    assert body["stream_status"] == "ok"
    assert body["coverage_complete"] is True
    assert len(body["days"]) == 14
    t = body["totals"]
    assert t["invalid_clicks"] == 13 * 5 + 40 + 14 * 10
    assert t["clicks"] == 13 * 95 + 5 + 60 + 14 * 30
    assert t["rate"] == t["invalid_clicks"] / (t["clicks"] + t["invalid_clicks"])
    by_id = {c["campaign_id"]: c for c in body["campaigns"]}
    assert by_id["11"]["ip_exclusion"] == "campaign"
    assert by_id["13"]["ip_exclusion"] == "account"
    assert body["campaigns"][0]["campaign_id"] == "13"  # most invalid clicks first

    codes = [(s["code"], s["campaign_id"], s["date"]) for s in body["signals"]]
    assert ("CQ-001", None, None) in codes  # account rate above 8 %
    assert ("CQ-003", "13", None) in codes  # PMax well above the account rate
    assert ("CQ-004", "13", None) in codes  # with the Display network on
    assert ("CQ-005", None, (TODAY - timedelta(days=3)).isoformat()) in codes
    assert not [c for c in codes if c[0] == "CQ-003" and c[1] == "11"]
    severities = [s["severity"] for s in body["signals"]]
    assert severities == sorted(severities, key={"high": 0, "medium": 1, "info": 2}.get)


def test_rejected_query_keeps_the_sync_and_says_so(h: Harness) -> None:
    ids = ready(h)
    h.tree["invalid_days"] = {ACC: invalid_rows()}
    h.tree["fail_queue"]["invalid_clicks"] = [
        AdsError("query_error:PROHIBITED_METRIC_IN_SELECT_OR_WHERE_CLAUSE")
    ]
    h.client.post("/api/v1/sync", json={"account_ids": [ids[ACC]]})
    assert jobs(h)[0]["status"] == "succeeded"
    body = quality(h, ids[ACC], TODAY - timedelta(days=6), TODAY)
    assert body["stream_status"] == "unavailable"
    assert body["stream_error"] == "query_error:PROHIBITED_METRIC_IN_SELECT_OR_WHERE_CLAUSE"
    assert body["coverage_complete"] is False
    assert body["totals"] == {"clicks": 0, "invalid_clicks": 0, "rate": None}
    assert body["signals"] == []


def test_transient_errors_are_retried(h: Harness) -> None:
    ids = ready(h)
    h.tree["invalid_days"] = {ACC: invalid_rows()}
    h.tree["fail_queue"]["invalid_clicks"] = [
        AdsError("internal_error:TRANSIENT_ERROR", retryable=True)
    ]
    h.client.post("/api/v1/sync", json={"account_ids": [ids[ACC]]})
    job = jobs(h)[0]
    assert job["operations_used"] == 14
    assert quality(h, ids[ACC], TODAY, TODAY)["stream_status"] == "ok"


def test_resync_replaces_the_window(h: Harness) -> None:
    acc = setup(h)
    h.tree["invalid_days"] = {ACC: [InvalidClickDayRow("11", TODAY, 10, 1)]}
    h.client.post("/api/v1/sync", json={"account_ids": [acc]})
    body = quality(h, acc, TODAY, TODAY)
    assert body["totals"] == {"clicks": 10, "invalid_clicks": 1, "rate": 1 / 11}
    # Days before the re-read window are kept.
    assert (
        quality(h, acc, TODAY - timedelta(days=10), TODAY - timedelta(days=10))["totals"][
            "invalid_clicks"
        ]
        == 15
    )


def test_validation(h: Harness) -> None:
    acc = setup(h)
    base = "/api/v1/reports/click-quality"
    r = h.client.get(base, params={"account_id": "nope", "date_from": TODAY, "date_to": TODAY})
    assert r.status_code == 404
    r = h.client.get(
        base, params={"account_id": acc, "date_from": TODAY, "date_to": TODAY - timedelta(days=1)}
    )
    assert r.json()["error"]["code"] == "invalid_range"
    r = h.client.get(
        base,
        params={"account_id": acc, "date_from": TODAY - timedelta(days=400), "date_to": TODAY},
    )
    assert r.json()["error"]["code"] == "range_too_long"


def _days(rates: list[tuple[int, int]]) -> list[DayPoint]:
    start = date(2026, 1, 1)
    return [DayPoint(start + timedelta(days=i), Counts(c, inv)) for i, (c, inv) in enumerate(rates)]


def test_low_volume_is_not_judged() -> None:
    camp_q = CampaignQuality("1", None, Counts(20, 20))  # 50 % but only 40 clicks
    assert _signals(Counts(60, 20), Counts(), _days([(5, 5)] * 10), [camp_q]) == []


def test_rate_rise_against_previous_period() -> None:
    sig = _signals(Counts(930, 70), Counts(990, 10), [], [])
    assert [s.code for s in sig] == ["CQ-002"]
    assert sig[0].values == {"rate": 0.07, "previous_rate": 0.01}


def test_spike_needs_a_week_of_baseline() -> None:
    six = _days([(95, 5)] * 5 + [(50, 50)])
    assert [s.code for s in _signals(Counts(), Counts(), six, [])] == []
    eight = _days([(95, 5)] * 7 + [(50, 50)])
    assert [s.code for s in _signals(Counts(), Counts(), eight, [])] == ["CQ-005"]


def test_ip_exclusion_levels_follow_the_help_page() -> None:
    assert ip_exclusion_level("SEARCH") == "campaign"
    assert ip_exclusion_level("VIDEO") == "account"
    assert ip_exclusion_level("PERFORMANCE_MAX") == "account"
    assert ip_exclusion_level("DEMAND_GEN") == "unknown"
    assert ip_exclusion_level(None) == "unknown"
