"""Phase 2: read-only sync engine and campaign reports (fake Google Ads)."""

from __future__ import annotations

import time
from datetime import date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from tests.google_harness import TREE, Harness, configure, connect
from webyuz_backend.db.base import utcnow
from webyuz_backend.db.models import (
    Campaign,
    CampaignDailyMetric,
    GoogleAdsAccount,
    LocationDailyMetric,
    SegmentDailyMetric,
    SyncJob,
)
from webyuz_backend.integrations.google_ads.gateway import (
    AdDayRow,
    AdGroupRow,
    AdRow,
    AdsError,
    CampaignDayRow,
    CampaignRow,
    ClientNode,
    ConversionActionRow,
    CustomerInfo,
    KeywordDayRow,
    KeywordRow,
    LocationDayRow,
    MetricValues,
    SearchTermDayRow,
    SegmentDayRow,
)
from webyuz_backend.services.sync import SyncWorker

TODAY = datetime.now(ZoneInfo("Europe/Istanbul")).date()


def camp(cid: str, name: str, status: str = "ENABLED") -> CampaignRow:
    return CampaignRow(
        cid,
        name,
        status,
        "ELIGIBLE",
        "SEARCH",
        "MAXIMIZE_CONVERSIONS",
        500_000_000,
        "2026-01-01 00:00:00",
        None,
    )


def day(
    cid: str, d: date, *, impr: int, clicks: int, cost_tl: float, conv: float, value: float
) -> CampaignDayRow:
    return CampaignDayRow(cid, d, impr, clicks, round(cost_tl * 1_000_000), conv, value, conv)


def sync_tree() -> dict[str, Any]:
    d0, d1 = TODAY, TODAY - timedelta(days=1)
    old = TODAY - timedelta(days=40)  # outside the 30-day backfill
    return {
        **TREE,
        "campaigns": {
            "2222222222": [camp("11", "Diş Implant Arama"), camp("12", "Marka", "PAUSED")],
            "3333333333": [camp("21", "Avukat Arama")],
        },
        "metrics": {
            "2222222222": [
                day("11", d0, impr=1000, clicks=50, cost_tl=250.0, conv=5, value=5000.0),
                day("11", d1, impr=500, clicks=25, cost_tl=125.5, conv=0, value=0.0),
                day("11", old, impr=9, clicks=9, cost_tl=9.0, conv=9, value=9.0),
            ],
            "3333333333": [day("21", d0, impr=0, clicks=0, cost_tl=0.0, conv=0, value=0.0)],
        },
        "ad_groups": {
            "2222222222": [
                AdGroupRow("101", "11", "İmplant", "ENABLED"),
                AdGroupRow("102", "12", "Marka", "ENABLED"),
            ]
        },
        "keywords": {
            "2222222222": [
                KeywordRow("101", "5001", "11", "diş implantı", "PHRASE", "ENABLED", 7),
                KeywordRow("101", "5002", "11", "implant fiyatları", "EXACT", "PAUSED", None),
            ]
        },
        "keyword_days": {
            "2222222222": [
                KeywordDayRow("101", "5001", d0, mv(800, 40, 200.0, 4, 4000.0)),
                KeywordDayRow("101", "5001", d1, mv(400, 20, 100.0, 0, 0.0)),
            ]
        },
        "term_days": {
            "2222222222": [
                SearchTermDayRow(
                    "11", "101", "DİŞ İMPLANTI FİYAT", "NONE", d0, mv(300, 20, 90.0, 2, 1500.0)
                ),
                SearchTermDayRow(
                    "11", "101", "DİŞ İMPLANTI FİYAT", "NONE", d1, mv(100, 5, 30.0, 0, 0.0)
                ),
                SearchTermDayRow(
                    "11", "101", "ücretsiz implant", "EXCLUDED", d0, mv(50, 4, 12.0, 0, 0.0)
                ),
            ]
        },
        "ads": {
            "2222222222": [
                rsa("101", "9001", "APPROVED", ()),
                rsa("101", "9002", "APPROVED_LIMITED", ("TRADEMARKS_IN_AD_TEXT",)),
            ]
        },
        "ad_days": {
            "2222222222": [
                AdDayRow("101", "9001", d0, mv(700, 35, 175.0, 4, 4000.0)),
                AdDayRow("101", "9002", d0, mv(300, 15, 75.0, 1, 1000.0)),
            ]
        },
        "conversion_actions": {
            "2222222222": [
                conv("7", "Telefon tıklaması", primary=False, counting="ONE_PER_CLICK"),
                conv("8", "Randevu formu", primary=True, counting="ONE_PER_CLICK", value=500.0),
                conv("9", "Sayfa görüntüleme", primary=True, counting="MANY_PER_CLICK"),
            ]
        },
        "segment_days": {
            "2222222222": [  # two campaigns, same hour and device: summed to one row
                SegmentDayRow(d0, 21, "MOBILE", mv(600, 30, 150.0, 3, 3000.0)),
                SegmentDayRow(d0, 21, "MOBILE", mv(100, 5, 25.0, 0, 0.0)),
            ]
        },
        "location_days": {
            "2222222222": [
                LocationDayRow("user_location", d0, "2792", "targeted", mv(900, 45, 225.0, 5, 0.0)),
                LocationDayRow("geographic", d0, "2792", "AREA_OF_INTEREST", mv(100, 5, 25, 0, 0)),
            ]
        },
        "fail_queue": {},
    }


def rsa(group: str, ad_id: str, approval: str, topics: tuple[str, ...]) -> AdRow:
    return AdRow(
        group,
        ad_id,
        "11",
        "RESPONSIVE_SEARCH_AD",
        "ENABLED",
        "GOOD",
        approval,
        "REVIEWED",
        topics,
        ("https://example.com/implant",),
        ("Diş İmplantı", "Ücretsiz Muayene"),
        ("Uzman kadro ile implant tedavisi.",),
        "implant",
        None,
    )


def conv(
    cid: str, name: str, *, primary: bool, counting: str, value: float | None = None
) -> ConversionActionRow:
    return ConversionActionRow(
        cid,
        name,
        "ENABLED",
        "WEBPAGE",
        "SUBMIT_LEAD_FORM",
        "WEBSITE",
        primary,
        primary,
        counting,
        value,
        "TRY" if value is not None else None,
        False if value is not None else None,
        30,
        1,
    )


def mv(impr: int, clicks: int, cost_tl: float, conv: float, value: float) -> MetricValues:
    return MetricValues(impr, clicks, round(cost_tl * 1_000_000), conv, value)


def ready(h: Harness) -> dict[str, str]:
    """Connect, discover and return customer_id -> internal account id."""
    configure(h)
    h.tree = sync_tree()
    cid = connect(h)
    assert h.client.post(f"/api/v1/google/connections/{cid}/discover").status_code == 200
    h.client.app.state.webyuz.sync._sleep = lambda _s: None  # type: ignore[attr-defined]
    return {a["customer_id"]: a["id"] for a in h.client.get("/api/v1/google/ads-accounts").json()}


def jobs(h: Harness) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = h.client.get("/api/v1/sync/jobs").json()
    return out


def report(h: Harness, account_id: str, d1: date, d2: date) -> dict[str, Any]:
    r = h.client.get(
        "/api/v1/reports/campaigns",
        params={"account_id": account_id, "date_from": d1.isoformat(), "date_to": d2.isoformat()},
    )
    assert r.status_code == 200, r.text
    body: dict[str, Any] = r.json()
    return body


def session(h: Harness) -> Any:
    return h.client.app.state.webyuz.session_factory()  # type: ignore[attr-defined]


def test_nothing_to_sync_before_discovery(h: Harness) -> None:
    configure(h)
    r = h.client.post("/api/v1/sync", json={})
    assert r.status_code == 202
    assert r.json()["queued"] == 0


def test_sync_all_uses_right_login_and_window(h: Harness) -> None:
    ids = ready(h)
    r = h.client.post("/api/v1/sync", json={}).json()
    assert r["queued"] == 3  # 2222, 3333, 4444; the MCC itself is skipped
    done = [j for j in jobs(h) if j["kind"] == "account_sync"]
    assert {j["status"] for j in done} == {"succeeded"}
    by_account = {j["ads_account_id"]: j for j in done}
    j = by_account[ids["2222222222"]]
    assert j["date_to"] == TODAY.isoformat()
    assert j["date_from"] == (TODAY - timedelta(days=29)).isoformat()
    assert j["operations_used"] == 13
    # 2 campaigns + 2 campaign days + 2 ad groups + 2 keywords + 2 keyword days + 3 term rows
    # + 2 ads + 2 ad days + 3 conversion actions + 2 hour/device rows + 2 location rows
    assert j["rows_written"] == 24

    calls = [c for gw in h.gateways for c in gw.calls if c[0] == "campaigns"]
    logins = {c[1]: c[2] for c in calls}
    assert logins["2222222222"] is None  # direct access preferred
    assert logins["3333333333"] == "1111111111"  # only reachable through the MCC


def test_report_totals_ratios_and_previous_period(h: Harness) -> None:
    ids = ready(h)
    h.client.post("/api/v1/sync", json={"account_ids": [ids["2222222222"]]})
    rep = report(h, ids["2222222222"], TODAY - timedelta(days=6), TODAY)
    assert rep["currency_code"] == "TRY"
    assert rep["coverage_complete"] is True
    t = rep["totals"]
    assert t["impressions"] == 1500
    assert t["clicks"] == 75
    assert t["cost_micros"] == 375_500_000
    assert t["conversions"] == 5
    assert t["conversions_value_micros"] == 5_000_000_000
    assert t["ctr"] == pytest.approx(0.05)
    assert t["average_cpc_micros"] == round(375_500_000 / 75)
    assert t["cost_per_conversion_micros"] == 75_100_000
    assert t["roas"] == pytest.approx(5000 / 375.5)
    assert rep["previous_to"] == (TODAY - timedelta(days=7)).isoformat()
    assert rep["previous_totals"]["impressions"] == 0
    assert rep["previous_totals"]["ctr"] is None  # no division by zero, no fake 0 %

    names = [c["name"] for c in rep["campaigns"]]
    assert names == ["Diş Implant Arama", "Marka"]  # by spend, zero-spend campaigns kept
    marka = rep["campaigns"][1]
    assert marka["status"] == "PAUSED"
    assert marka["metrics"]["clicks"] == 0
    assert marka["metrics"]["average_cpc_micros"] is None


def test_report_flags_unsynced_ranges(h: Harness) -> None:
    ids = ready(h)
    assert report(h, ids["2222222222"], TODAY, TODAY)["coverage_complete"] is False
    h.client.post("/api/v1/sync", json={"account_ids": [ids["2222222222"]]})
    long_ago = report(h, ids["2222222222"], TODAY - timedelta(days=60), TODAY)
    assert long_ago["coverage_complete"] is False
    assert long_ago["totals"]["impressions"] == 1500  # data outside the window was never fetched


def test_resync_is_idempotent_and_rereads_conversion_lag(h: Harness) -> None:
    ids = ready(h)
    acc = ids["2222222222"]
    h.client.post("/api/v1/sync", json={"account_ids": [acc]})
    # Google restates yesterday (late conversions).
    h.tree["metrics"]["2222222222"][1] = day(
        "11", TODAY - timedelta(days=1), impr=500, clicks=25, cost_tl=125.5, conv=2, value=900.0
    )
    h.client.post("/api/v1/sync", json={"account_ids": [acc]})
    second = next(j for j in jobs(h) if j["ads_account_id"] == acc)
    assert second["date_from"] == (TODAY - timedelta(days=3)).isoformat()
    rep = report(h, acc, TODAY - timedelta(days=6), TODAY)
    assert rep["totals"]["impressions"] == 1500  # not doubled
    assert rep["totals"]["conversions"] == 7
    with session(h) as s:
        assert s.query(CampaignDailyMetric).filter_by(ads_account_id=acc).count() == 2


def test_audit_streams_are_stored_and_summed(h: Harness) -> None:
    ids = ready(h)
    tree = sync_tree()
    tree["campaigns"]["2222222222"][0] = CampaignRow(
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
    tree["metrics"]["2222222222"][0] = CampaignDayRow(
        "11", TODAY, 1000, 50, 250_000_000, 5, 5000.0, 5, 0.0999, 0.35, 0.2
    )
    h.tree = tree
    h.client.post("/api/v1/sync", json={"account_ids": [ids["2222222222"]]})
    acc = ids["2222222222"]
    with session(h) as s:
        c = s.query(Campaign).filter_by(ads_account_id=acc, campaign_id="11").one()
        assert (c.target_content_network, c.positive_geo_target_type) == (
            True,
            "PRESENCE_OR_INTEREST",
        )
        assert s.get(GoogleAdsAccount, acc).auto_tagging_enabled is False
        d = s.get(CampaignDailyMetric, (acc, "11", TODAY))
        assert (d.search_impression_share, d.search_budget_lost_is) == (0.0999, 0.35)
        seg = s.query(SegmentDailyMetric).filter_by(ads_account_id=acc).one()
        assert (seg.hour, seg.device, seg.clicks, seg.cost_micros) == (21, "MOBILE", 35, 175e6)
        views = {r.view: r.dimension for r in s.query(LocationDailyMetric).all()}
        assert views == {"user_location": "targeted", "geographic": "AREA_OF_INTEREST"}
        assert s.query(SyncJob).filter_by(ads_account_id=acc).one().data_version == 3


def test_sync_after_upgrade_backfills_new_streams(h: Harness) -> None:
    ids = ready(h)
    acc = ids["2222222222"]
    with session(h) as s:  # a sync from before the new streams existed
        s.add(
            SyncJob(
                kind="account_sync",
                status="succeeded",
                ads_account_id=acc,
                finished_at=utcnow(),
                date_from=TODAY - timedelta(days=29),
                date_to=TODAY,
                data_version=1,
            )
        )
        s.commit()
    h.client.post("/api/v1/sync", json={"account_ids": [acc]})
    newest = jobs(h)[0]
    assert newest["date_from"] == (TODAY - timedelta(days=29)).isoformat()  # full window again
    h.client.post("/api/v1/sync", json={"account_ids": [acc]})
    assert jobs(h)[0]["date_from"] == (TODAY - timedelta(days=3)).isoformat()


def test_operation_budget_is_enforced(h: Harness) -> None:
    ids = ready(h)
    h.client.patch("/api/v1/settings", json={"ads_daily_operation_budget": 50})
    usage = h.client.get("/api/v1/sync/usage").json()
    assert usage == {"operations_used_24h": 4, "daily_budget": 50}  # the discovery run
    with session(h) as s:
        s.add(
            SyncJob(kind="discovery", status="succeeded", finished_at=utcnow(), operations_used=46)
        )
        s.commit()
    h.client.post("/api/v1/sync", json={"account_ids": [ids["2222222222"]]})
    assert jobs(h)[0]["status"] == "failed"
    assert jobs(h)[0]["error_code"] == "operation_budget_exceeded"
    # Discovery is blocked too.
    conn = h.client.get("/api/v1/google/connections").json()[0]["id"]
    r = h.client.post(f"/api/v1/google/connections/{conn}/discover")
    assert r.status_code == 409
    assert r.json()["error"]["code"] == "operation_budget_exceeded"


def test_retryable_errors_are_retried(h: Harness) -> None:
    ids = ready(h)
    h.tree["fail_queue"]["campaigns"] = [
        AdsError("quota_error:RESOURCE_TEMPORARILY_EXHAUSTED", retryable=True)
    ]
    h.client.post("/api/v1/sync", json={"account_ids": [ids["2222222222"]]})
    job = jobs(h)[0]
    assert job["status"] == "succeeded"
    assert job["attempts"] == 2
    assert job["operations_used"] == 14  # the failed request counts too


def test_permission_error_fails_without_retry(h: Harness) -> None:
    ids = ready(h)
    h.tree["fail_queue"]["campaigns"] = [AdsError("authorization_error:USER_PERMISSION_DENIED")]
    h.client.post("/api/v1/sync", json={"account_ids": [ids["2222222222"]]})
    job = jobs(h)[0]
    assert job["status"] == "failed"
    assert job["attempts"] == 1
    assert job["error_code"] == "ads:authorization_error:USER_PERMISSION_DENIED"


def test_auth_error_marks_connection(h: Harness) -> None:
    ids = ready(h)
    h.tree["fail_queue"]["campaigns"] = [
        AdsError("authentication_error:OAUTH_TOKEN_REVOKED", needs_reauth=True)
    ]
    h.client.post("/api/v1/sync", json={"account_ids": [ids["2222222222"]]})
    assert h.client.get("/api/v1/google/connections").json()[0]["status"] == "needs_reauth"
    # No active path left: further syncs are skipped, not attempted.
    r = h.client.post("/api/v1/sync", json={}).json()
    assert r["queued"] == 0
    assert r["skipped_no_access"] == 3


def test_enqueue_validation(h: Harness) -> None:
    ids = ready(h)
    r = h.client.post("/api/v1/sync", json={"account_ids": [ids["1111111111"]]})
    assert r.status_code == 409
    assert r.json()["error"]["code"] == "manager_account"
    assert h.client.post("/api/v1/sync", json={"account_ids": ["nope"]}).status_code == 404


def test_open_job_is_not_duplicated(h: Harness) -> None:
    ids = ready(h)
    with session(h) as s:
        s.add(SyncJob(kind="account_sync", ads_account_id=ids["2222222222"], status="running"))
        s.commit()
    r = h.client.post("/api/v1/sync", json={"account_ids": [ids["2222222222"]]}).json()
    assert r == {"queued": 0, "job_ids": [], "skipped_open": 1, "skipped_no_access": 0}


def test_interrupted_jobs_are_closed_on_start(h: Harness) -> None:
    ready(h)
    factory = h.client.app.state.webyuz.session_factory  # type: ignore[attr-defined]
    with factory() as s:
        s.add(SyncJob(kind="account_sync", status="running"))
        s.commit()
    assert SyncWorker.mark_interrupted(factory) == 1
    assert jobs(h)[0]["error_code"] == "interrupted"


def test_threaded_worker(h: Harness) -> None:
    ready(h)
    state = h.client.app.state.webyuz  # type: ignore[attr-defined]
    worker = SyncWorker(
        state.session_factory,
        state.secret_store,
        state.settings.keyring_service,
        state.google,
        max_workers=2,
    )
    state.sync = worker
    try:
        r = h.client.post("/api/v1/sync", json={}).json()
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            statuses = {j["status"] for j in jobs(h) if j["id"] in r["job_ids"]}
            if statuses == {"succeeded"}:
                break
            time.sleep(0.05)
        assert statuses == {"succeeded"}
    finally:
        worker.shutdown()


def test_report_validation(h: Harness) -> None:
    ids = ready(h)
    acc = ids["2222222222"]
    bad = h.client.get(
        "/api/v1/reports/campaigns",
        params={"account_id": acc, "date_from": "2026-12-10", "date_to": "2026-12-01"},
    )
    assert bad.json()["error"]["code"] == "invalid_range"
    long = h.client.get(
        "/api/v1/reports/campaigns",
        params={"account_id": acc, "date_from": "2024-01-01", "date_to": "2026-12-01"},
    )
    assert long.json()["error"]["code"] == "range_too_long"
    assert (
        h.client.get(
            "/api/v1/reports/campaigns",
            params={"account_id": "x", "date_from": "2026-12-01", "date_to": "2026-12-01"},
        ).status_code
        == 404
    )


def keyword_report(
    h: Harness, account_id: str, d1: date, d2: date, path: str = "keywords", **extra: Any
) -> dict[str, Any]:
    r = h.client.get(
        f"/api/v1/reports/{path}",
        params={
            "account_id": account_id,
            "date_from": d1.isoformat(),
            "date_to": d2.isoformat(),
            **extra,
        },
    )
    assert r.status_code == 200, r.text
    body: dict[str, Any] = r.json()
    return body


def test_keyword_report(h: Harness) -> None:
    ids = ready(h)
    acc = ids["2222222222"]
    h.client.post("/api/v1/sync", json={"account_ids": [acc]})
    rep = keyword_report(h, acc, TODAY - timedelta(days=6), TODAY)
    assert rep["coverage_complete"] is True
    first, second = rep["keywords"]
    assert first["text"] == "diş implantı"
    assert first["quality_score"] == 7
    assert first["ad_group_name"] == "İmplant"
    assert first["campaign_name"] == "Diş Implant Arama"
    assert first["metrics"]["clicks"] == 60
    assert first["metrics"]["cost_micros"] == 300_000_000
    # A keyword without traffic is still listed (zero is real here: it was synced).
    assert second["text"] == "implant fiyatları"
    assert second["quality_score"] is None  # Google had too little data
    assert second["metrics"]["impressions"] == 0


def test_search_term_report_aggregates_and_filters(h: Harness) -> None:
    ids = ready(h)
    acc = ids["2222222222"]
    h.client.post("/api/v1/sync", json={"account_ids": [acc]})
    rep = keyword_report(h, acc, TODAY - timedelta(days=6), TODAY, path="search-terms")
    assert rep["total"] == 2
    top = rep["search_terms"][0]
    assert top["search_term"] == "DİŞ İMPLANTI FİYAT"
    assert top["metrics"]["clicks"] == 25  # two days summed
    assert top["metrics"]["conversions"] == 2
    assert top["campaign_name"] == "Diş Implant Arama"
    assert rep["search_terms"][1]["status"] == "EXCLUDED"
    # Turkish-aware, accent-insensitive filter.
    found = keyword_report(
        h, acc, TODAY - timedelta(days=6), TODAY, path="search-terms", q="dis implanti"
    )
    assert [t["search_term"] for t in found["search_terms"]] == ["DİŞ İMPLANTI FİYAT"]
    limited = keyword_report(h, acc, TODAY - timedelta(days=6), TODAY, path="search-terms", limit=1)
    assert limited["total"] == 2
    assert len(limited["search_terms"]) == 1


def test_removed_keywords_disappear_on_resync(h: Harness) -> None:
    ids = ready(h)
    acc = ids["2222222222"]
    h.client.post("/api/v1/sync", json={"account_ids": [acc]})
    h.tree["keywords"]["2222222222"] = h.tree["keywords"]["2222222222"][:1]
    h.client.post("/api/v1/sync", json={"account_ids": [acc]})
    rep = keyword_report(h, acc, TODAY - timedelta(days=6), TODAY)
    assert [k["text"] for k in rep["keywords"]] == ["diş implantı"]


def test_duplicate_term_rows_from_google_are_merged(h: Harness) -> None:
    ids = ready(h)
    acc = ids["2222222222"]
    dup = SearchTermDayRow(
        "11", "101", "ücretsiz implant", "EXCLUDED", TODAY, mv(10, 1, 1.0, 0, 0.0)
    )
    h.tree["term_days"]["2222222222"].append(dup)
    h.client.post("/api/v1/sync", json={"account_ids": [acc]})
    assert jobs(h)[0]["status"] == "succeeded"
    rep = keyword_report(h, acc, TODAY, TODAY, path="search-terms", q="ücretsiz")
    assert rep["search_terms"][0]["metrics"]["impressions"] == 60


def test_ad_report_keeps_policy_and_text(h: Harness) -> None:
    ids = ready(h)
    acc = ids["2222222222"]
    h.client.post("/api/v1/sync", json={"account_ids": [acc]})
    rep = keyword_report(h, acc, TODAY - timedelta(days=6), TODAY, path="ads")
    assert rep["coverage_complete"] is True
    first, second = rep["ads"]
    assert first["ad_id"] == "9001"
    assert first["metrics"]["cost_micros"] == 175_000_000
    assert first["headlines"] == ["Diş İmplantı", "Ücretsiz Muayene"]
    assert first["ad_group_name"] == "İmplant"
    assert first["campaign_name"] == "Diş Implant Arama"
    assert second["approval_status"] == "APPROVED_LIMITED"
    assert second["policy_topics"] == ["TRADEMARKS_IN_AD_TEXT"]


def test_removed_ad_keeps_its_metrics(h: Harness) -> None:
    ids = ready(h)
    acc = ids["2222222222"]
    h.client.post("/api/v1/sync", json={"account_ids": [acc]})
    h.tree["ads"]["2222222222"] = h.tree["ads"]["2222222222"][:1]
    h.client.post("/api/v1/sync", json={"account_ids": [acc]})
    rep = keyword_report(h, acc, TODAY, TODAY, path="ads")
    gone = next(a for a in rep["ads"] if a["ad_id"] == "9002")
    assert gone["status"] is None
    assert gone["headlines"] == []
    assert gone["metrics"]["clicks"] == 15


def test_conversion_actions_snapshot(h: Harness) -> None:
    ids = ready(h)
    acc = ids["2222222222"]
    r = h.client.get("/api/v1/reports/conversion-actions", params={"account_id": acc})
    assert r.status_code == 200
    assert r.json()["conversion_actions"] == []  # nothing synced yet: an empty list, not zeros
    h.client.post("/api/v1/sync", json={"account_ids": [acc]})
    body = h.client.get("/api/v1/reports/conversion-actions", params={"account_id": acc}).json()
    rows = body["conversion_actions"]
    # Primary actions first, then by name (Turkish-aware).
    assert [c["name"] for c in rows] == ["Randevu formu", "Sayfa görüntüleme", "Telefon tıklaması"]
    assert rows[0]["default_value_micros"] == 500_000_000
    assert rows[0]["default_currency_code"] == "TRY"
    assert rows[1]["counting_type"] == "MANY_PER_CLICK"
    assert rows[2]["primary_for_goal"] is False
    assert rows[1]["default_value_micros"] is None
    missing = h.client.get("/api/v1/reports/conversion-actions", params={"account_id": "nope"})
    assert missing.status_code == 404


def test_accounts_overview_keeps_currencies_apart(h: Harness) -> None:
    configure(h)
    tree = sync_tree()
    eur = CustomerInfo(
        "3333333333", "Avukatlık Bürosu", "EUR", "Europe/Berlin", False, False, "ENABLED"
    )
    tree["clients"] = {
        "1111111111": [
            n if n.customer.customer_id != "3333333333" else ClientNode(eur, 1)
            for n in tree["clients"]["1111111111"]
        ]
    }
    # The EUR account syncs in its own time zone, which can still be "yesterday" vs Istanbul.
    eur_today = datetime.now(ZoneInfo("Europe/Berlin")).date()
    tree["metrics"]["3333333333"] = [
        day("21", eur_today, impr=100, clicks=10, cost_tl=40.0, conv=1, value=0.0)
    ]
    h.tree = tree
    cid = connect(h)
    assert h.client.post(f"/api/v1/google/connections/{cid}/discover").status_code == 200
    ids = {a["customer_id"]: a["id"] for a in h.client.get("/api/v1/google/ads-accounts").json()}
    h.client.post("/api/v1/sync", json={"account_ids": [ids["2222222222"], ids["3333333333"]]})
    r = h.client.get(
        "/api/v1/reports/accounts",
        params={"date_from": (TODAY - timedelta(days=6)).isoformat(), "date_to": TODAY.isoformat()},
    )
    assert r.status_code == 200, r.text
    body = r.json()
    by_cur = {g["currency_code"]: g for g in body["currencies"]}
    assert set(by_cur) == {"TRY", "EUR"}  # never one mixed total
    assert by_cur["TRY"]["totals"]["cost_micros"] == 375_500_000
    assert by_cur["EUR"]["totals"]["cost_micros"] == 40_000_000
    assert by_cur["TRY"]["accounts"] == 1
    # Synced accounts first (by cost), the never-synced one last and without coverage.
    names = [a["account_name"] for a in body["accounts"]]
    assert names == ["Diş Kliniği", "Avukatlık Bürosu", "Gizli Hesap"]
    assert body["accounts"][2]["synced_to"] is None
    assert body["accounts"][2]["coverage_complete"] is False
    assert all(a["account_name"] != "Ajans MCC" for a in body["accounts"])
    bad = h.client.get(
        "/api/v1/reports/accounts", params={"date_from": "2026-12-10", "date_to": "2026-12-01"}
    )
    assert bad.json()["error"]["code"] == "invalid_range"


def scheduler(h: Harness) -> Any:
    return h.client.app.state.webyuz.scheduler  # type: ignore[attr-defined]


def test_scheduled_sync_is_off_by_default_and_respects_interval(h: Harness) -> None:
    ready(h)
    assert scheduler(h).tick() == []  # off by default: nothing runs without the user's opt-in
    h.client.patch("/api/v1/settings", json={"auto_sync_enabled": True})
    queued = scheduler(h).tick()
    assert len(queued) == 3  # 2222, 3333, 4444 (the MCC is never synced)
    assert {j["status"] for j in jobs(h)[:3]} == {"succeeded"}
    assert scheduler(h).tick() == []  # all synced within the interval
    later = utcnow() + timedelta(hours=25)
    assert len(scheduler(h).tick(later)) == 3


def test_scheduled_sync_does_not_retry_failures_every_tick(h: Harness) -> None:
    ready(h)
    h.client.patch("/api/v1/settings", json={"auto_sync_enabled": True})
    h.tree["fail_queue"]["campaigns"] = [AdsError("authorization_error:CUSTOMER_NOT_ENABLED")]
    scheduler(h).tick()
    assert any(j["status"] == "failed" for j in jobs(h))
    assert scheduler(h).tick() == []


def test_scheduled_sync_stays_within_the_operation_budget(h: Harness) -> None:
    ready(h)
    h.client.patch(
        "/api/v1/settings", json={"auto_sync_enabled": True, "ads_daily_operation_budget": 50}
    )
    with session(h) as s:  # 4 (discovery) + 30 used: 16 left, room for one 9-operation sync
        s.add(
            SyncJob(kind="discovery", status="succeeded", finished_at=utcnow(), operations_used=30)
        )
        s.commit()
    assert len(scheduler(h).tick()) == 1
    assert all(j["error_code"] != "operation_budget_exceeded" for j in jobs(h))
    assert scheduler(h).tick() == []  # budget now spent; nothing queued to fail


def notes(h: Harness) -> dict[str, Any]:
    body: dict[str, Any] = h.client.get("/api/v1/notifications").json()
    return body


def test_notifications_follow_state_and_read_marks(h: Harness) -> None:
    ids = ready(h)
    acc = ids["2222222222"]
    assert notes(h) == {"unread": 0, "items": []}
    h.tree["fail_queue"]["campaigns"] = [AdsError("authorization_error:CUSTOMER_NOT_ENABLED")]
    h.client.post("/api/v1/sync", json={"account_ids": [acc]})
    n = notes(h)
    assert n["unread"] == 1
    item = n["items"][0]
    assert item["kind"] == "sync_failed"
    assert item["params"] == {
        "account": "Diş Kliniği",
        "code": "ads:authorization_error:CUSTOMER_NOT_ENABLED",
    }
    assert item["entity_id"] == acc
    # Read state is kept.
    r = h.client.post("/api/v1/notifications/read", json={"keys": [item["key"]]})
    assert r.json() == {"marked": 1}
    assert notes(h)["unread"] == 0
    assert notes(h)["items"][0]["read"] is True
    # A successful sync removes the alert entirely.
    h.client.post("/api/v1/sync", json={"account_ids": [acc]})
    assert notes(h)["items"] == []
    # A new failure is a new alert, unread again.
    h.tree["fail_queue"]["campaigns"] = [AdsError("authorization_error:CUSTOMER_NOT_ENABLED")]
    h.client.post("/api/v1/sync", json={"account_ids": [acc]})
    assert notes(h)["unread"] == 1


def test_reauth_and_budget_alerts(h: Harness) -> None:
    ids = ready(h)
    h.tree["fail_queue"]["campaigns"] = [
        AdsError("authentication_error:OAUTH_TOKEN_REVOKED", needs_reauth=True)
    ]
    h.client.post("/api/v1/sync", json={"account_ids": [ids["2222222222"]]})
    kinds = [i["kind"] for i in notes(h)["items"]]
    assert kinds[0] == "needs_reauth"  # danger first
    assert "sync_failed" in kinds
    assert notes(h)["items"][0]["params"]["email"]
    h.client.patch("/api/v1/settings", json={"ads_daily_operation_budget": 50})
    with session(h) as s:
        s.add(
            SyncJob(kind="discovery", status="succeeded", finished_at=utcnow(), operations_used=40)
        )
        s.commit()
    budget = next(i for i in notes(h)["items"] if i["kind"] == "budget_high")
    assert budget["severity"] == "warning"
    assert budget["params"]["budget"] == 50
    assert h.client.post("/api/v1/notifications/read", json={}).json()["marked"] == 3
    assert notes(h)["unread"] == 0
    bad = h.client.post("/api/v1/notifications/read", json={"keys": ["x"] * 501})
    assert bad.status_code == 422
