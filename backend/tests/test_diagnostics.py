"""Live API diagnostics (ADR-032), against the fake Google gateway and fake Meta."""

from __future__ import annotations

from typing import Any

from fastapi.testclient import TestClient

from tests.google_harness import Harness
from tests.test_audit import synced
from tests.test_meta_ads import BASE, META_TOKEN, FakeMeta, _set_token
from webyuz_backend.integrations.google_ads.gateway import AdsError
from webyuz_backend.integrations.meta_ads.gateway import MetaApiError
from webyuz_backend.services.diagnostics import mask

GOOGLE_CHECKS = [
    "campaign",
    "campaign_metrics",
    "ad_group",
    "keyword",
    "keyword_metrics",
    "search_term_metrics",
    "ad",
    "ad_metrics",
    "conversion_action",
    "device_hour_metrics",
    "location_metrics",
    "invalid_clicks",
]


def _usage(h: Harness) -> int:
    body: dict[str, Any] = h.client.get("/api/v1/sync/usage").json()
    return int(body["operations_used_24h"])


def test_mask_keeps_last_four_digits() -> None:
    assert mask("2222221234") == "…1234"
    assert mask("act_987654") == "…7654"
    assert mask("12") == "…"


def test_google_diagnostics_runs_every_read_once(h: Harness) -> None:
    acc = synced(h)
    before = _usage(h)
    r = h.client.post("/api/v1/diagnostics/google", json={"account_id": acc})
    assert r.status_code == 200, r.text
    body = r.json()
    assert [c["name"] for c in body["checks"]] == GOOGLE_CHECKS
    assert body["failed"] == 0
    assert body["ok"] == len(GOOGLE_CHECKS)
    assert body["operations_used"] == 13
    assert _usage(h) == before + 13  # counted toward the daily budget
    assert body["account_ref"] == "…2222"
    assert "2222222222" not in body["text"]
    names = {a["descriptive_name"] for a in h.client.get("/api/v1/google/ads-accounts").json()}
    assert all(n not in body["text"] for n in names if n)  # no account names in the shared text
    assert "[OK]   campaign:" in body["text"]
    # A diagnostic is not a sync: the account's sync state is untouched.
    jobs = h.client.get("/api/v1/sync/jobs").json()
    diag = [j for j in jobs if j["kind"] == "diagnostic"]
    assert len(diag) == 1
    assert diag[0]["ads_account_id"] is None


def test_google_diagnostics_reports_rejected_query_with_detail(h: Harness) -> None:
    acc = synced(h)
    h.tree.setdefault("fail_queue", {})["invalid_clicks"] = [
        AdsError(
            "query_error:PROHIBITED_METRIC_IN_SELECT_OR_WHERE_CLAUSE",
            detail="Cannot select metrics.invalid_clicks with segments.date",
        )
    ]
    body = h.client.post("/api/v1/diagnostics/google", json={"account_id": acc}).json()
    bad = next(c for c in body["checks"] if c["name"] == "invalid_clicks")
    assert bad["status"] == "error"
    assert bad["code"].startswith("query_error:")
    assert "metrics.invalid_clicks" in bad["detail"]
    assert body["failed"] == 1
    assert "[HATA] invalid_clicks: query_error:" in body["text"]


def test_google_diagnostics_stops_on_authorization_error(h: Harness) -> None:
    acc = synced(h)
    h.tree.setdefault("fail_queue", {})["campaigns"] = [
        AdsError("authorization_error:USER_PERMISSION_DENIED")
    ]
    body = h.client.post("/api/v1/diagnostics/google", json={"account_id": acc}).json()
    statuses = [c["status"] for c in body["checks"]]
    assert statuses[0] == "error"
    assert set(statuses[1:]) == {"skipped"}
    assert body["operations_used"] == 1


def test_google_diagnostics_needs_an_account_and_budget(h: Harness) -> None:
    assert (
        h.client.post("/api/v1/diagnostics/google", json={"account_id": "nope"}).status_code == 404
    )
    acc = synced(h)
    h.client.patch("/api/v1/settings", json={"ads_daily_operation_budget": 50})
    codes = []
    for _ in range(4):
        r = h.client.post("/api/v1/diagnostics/google", json={"account_id": acc})
        codes.append(r.status_code)
        if r.status_code != 200:
            assert r.json()["error"]["code"] == "operation_budget_exceeded"
            break
    assert codes[-1] == 409
    assert _usage(h) <= 50


def test_meta_diagnostics(mclient: TestClient, meta: FakeMeta) -> None:
    r = mclient.post("/api/v1/diagnostics/meta", json={})
    assert r.json()["error"]["code"] == "meta_token_missing"
    _set_token(mclient)
    no_account = mclient.post("/api/v1/diagnostics/meta", json={}).json()
    assert [c["status"] for c in no_account["checks"]] == [
        "ok",
        "ok",
        "skipped",
        "skipped",
        "skipped",
    ]
    mclient.post(f"{BASE}/accounts/discover")
    body = mclient.post("/api/v1/diagnostics/meta", json={"account_id": "act_100"}).json()
    assert [c["name"] for c in body["checks"]] == [
        "me",
        "ad_accounts",
        "campaigns",
        "insights_account",
        "insights_campaign",
    ]
    assert body["failed"] == 0
    assert body["account_ref"] == "…"  # fewer than four digits
    assert META_TOKEN not in body["text"]
    # Nothing was synced by the check.
    acc = next(a for a in mclient.get(f"{BASE}/accounts").json() if a["id"] == "act_100")
    assert acc["synced_from"] is None


def test_meta_diagnostics_token_error_skips_the_rest(mclient: TestClient, meta: FakeMeta) -> None:
    _set_token(mclient)
    meta.fail = MetaApiError("meta_token_invalid")
    body = mclient.post("/api/v1/diagnostics/meta", json={}).json()
    assert body["checks"][0]["code"] == "meta_token_invalid"
    assert {c["status"] for c in body["checks"][1:]} == {"skipped"}
