"""Phase 6: optional read-only GA4 + Tag Manager access (ADR-024). Google is faked."""

from __future__ import annotations

import json
from typing import Any

import httpx

from tests.google_harness import Harness, browser_that, wait_flow
from tests.test_audit import ready, synced
from tests.test_site_audit import fake_site
from tests.test_sync import sync_tree
from webyuz_backend.integrations.google_auth.oauth import (
    ADWORDS_SCOPE,
    ANALYTICS_SCOPE,
    TAGMANAGER_SCOPE,
)
from webyuz_backend.integrations.google_measurement import _error_code
from webyuz_backend.webaudit.measurement import MeasurementContext, evaluate_measurement

BASE = f"openid https://www.googleapis.com/auth/userinfo.email {ADWORDS_SCOPE}"


def add_measurement(h: Harness, conn_id: str, granted: str) -> dict[str, Any]:
    h.google.grant_scopes = granted
    browser_that(h)
    r = h.client.post(f"/api/v1/google/connections/{conn_id}/authorize-measurement")
    assert r.status_code == 201, r.text
    return wait_flow(h, r.json()["flow_id"])


def connection(h: Harness, conn_id: str) -> dict[str, Any]:
    return next(c for c in h.client.get("/api/v1/google/connections").json() if c["id"] == conn_id)


def test_measurement_consent_is_incremental_and_read_only(h: Harness) -> None:
    ready(h)
    conn_id = h.client.get("/api/v1/google/connections").json()[0]["id"]
    done = add_measurement(h, conn_id, f"{BASE} {ANALYTICS_SCOPE} {TAGMANAGER_SCOPE}")
    assert done["status"] == "completed", done
    p = h.google.last_auth_params
    assert p["include_granted_scopes"] == "true"
    assert p["login_hint"] == h.google.email
    scopes = p["scope"].split()
    assert ANALYTICS_SCOPE in scopes
    assert TAGMANAGER_SCOPE in scopes
    assert ADWORDS_SCOPE in scopes
    assert not any(s.endswith((".edit", ".edit.containers", "/analytics")) for s in scopes)
    granted = connection(h, conn_id)["granted_scopes"]
    assert ANALYTICS_SCOPE in granted
    assert TAGMANAGER_SCOPE in granted
    assert ADWORDS_SCOPE in granted
    assert h.google.revoked == []  # the old grant is never revoked (ADR-013)


def test_measurement_consent_refuses_another_google_account(h: Harness) -> None:
    ready(h)
    conn_id = h.client.get("/api/v1/google/connections").json()[0]["id"]
    before = dict(h.store._data)
    h.google.subject = "9999999"  # the user picked another account in the browser
    done = add_measurement(h, conn_id, f"{BASE} {ANALYTICS_SCOPE}")
    assert done["status"] == "failed"
    assert done["error_code"] == "account_mismatch"
    assert h.google.revoked == []
    assert ANALYTICS_SCOPE not in connection(h, conn_id)["granted_scopes"]
    assert dict(h.store._data) == before  # nothing stored, old token kept
    assert len(h.client.get("/api/v1/google/connections").json()) == 1


def fake_apis(calls: list[httpx.Request], *, paused: bool = True) -> Any:
    site = fake_site([])

    def handler(req: httpx.Request) -> httpx.Response:
        host, path = req.url.host, req.url.path
        if host in {
            "analyticsadmin.googleapis.com",
            "analyticsdata.googleapis.com",
            "tagmanager.googleapis.com",
        }:
            calls.append(req)
            assert req.headers["Authorization"] == "Bearer ya29.x"  # access token only
        if host == "analyticsadmin.googleapis.com":
            assert req.method == "GET"
            if path == "/v1beta/properties/123456789/keyEvents":
                return httpx.Response(200, json={})
            if path == "/v1beta/properties/123456789/googleAdsLinks":
                return httpx.Response(
                    200,
                    json={
                        "googleAdsLinks": [{"customerId": "5555555555", "canManageClients": False}]
                    },
                )
        if host == "analyticsdata.googleapis.com":
            assert req.method == "POST"
            assert path == "/v1beta/properties/123456789:runReport"
            body = json.loads(req.content)
            assert [d["name"] for d in body["dimensions"]] == [
                "sessionSource",
                "sessionMedium",
                "sessionCampaignName",
            ]
            row = {
                "dimensionValues": [
                    {"value": "google"},
                    {"value": "organic"},
                    {"value": "(organic)"},
                ],
                "metricValues": [{"value": "40"}, {"value": "30"}, {"value": "2"}],
            }
            return httpx.Response(200, json={"rows": [row], "rowCount": 1})
        if host == "tagmanager.googleapis.com":
            assert req.method == "GET"
            if path == "/tagmanager/v2/accounts":
                return httpx.Response(200, json={"account": [{"path": "accounts/77"}]})
            if path == "/tagmanager/v2/accounts/77/containers":
                return httpx.Response(
                    200,
                    json={
                        "container": [
                            {
                                "path": "accounts/77/containers/88",
                                "publicId": "GTM-ABC1234",
                                "name": "Site",
                            }
                        ]
                    },
                )
            if path == "/tagmanager/v2/accounts/77/containers/88/versions:live":
                return httpx.Response(
                    200,
                    json={
                        "containerVersionId": "12",
                        "tag": [
                            {"name": "Ads dönüşüm", "type": "awct", "paused": paused},
                            {"name": "GA4", "type": "gaawe"},
                        ],
                    },
                )
        if host.endswith("googleapis.com"):
            return httpx.Response(404, json={"error": {"status": "NOT_FOUND"}})
        return site(req)

    return handler


def test_site_audit_reads_ga4_and_gtm_and_flags_problems(h: Harness) -> None:
    acc = synced(h, {"ads": sync_tree()["ads"]})
    conn_id = h.client.get("/api/v1/google/connections").json()[0]["id"]
    assert (
        add_measurement(h, conn_id, f"{BASE} {ANALYTICS_SCOPE} {TAGMANAGER_SCOPE}")["status"]
        == "completed"
    )
    calls: list[httpx.Request] = []
    h.site = fake_apis(calls)
    c = h.client.post(
        "/api/v1/clients",
        json={
            "name": "Gülüş",
            "website": "https://www.gulus.example",
            "profile": {
                "ads_account_id": acc,
                "ga4_property_id": "123456789",
                "gtm_container_id": "GTM-ABC1234",
            },
        },
    ).json()
    r = h.client.post("/api/v1/site-audits", json={"client_id": c["id"], "measurement": True})
    audit = h.client.get(f"/api/v1/site-audits/{r.json()['id']}").json()
    assert audit["status"] == "succeeded", audit
    m = audit["measurement"]
    assert m["ga4_error"] is None
    assert m["gtm_error"] is None
    assert m["ga4"]["traffic"]["sessions"] == 40
    assert m["ga4"]["traffic"]["google_cpc_sessions"] == 0
    assert m["gtm"]["path"] == "accounts/77/containers/88"
    assert m["gtm"]["live"]["tags"][0] == {"name": "Ads dönüşüm", "type": "awct", "paused": True}
    rules = {f["rule_id"] for f in audit["findings"]}
    assert {"MSR-001", "MSR-002", "MSR-007"} <= rules
    assert m["requests"] == 6  # keyEvents, links, report, GTM accounts, containers, live

    # The second audit reuses the container path: one Tag Manager request.
    calls.clear()
    r = h.client.post("/api/v1/site-audits", json={"client_id": c["id"], "measurement": True})
    audit = h.client.get(f"/api/v1/site-audits/{r.json()['id']}").json()
    assert [str(x.url.path) for x in calls if x.url.host == "tagmanager.googleapis.com"] == [
        "/tagmanager/v2/accounts/77/containers/88/versions:live"
    ]


def test_measurement_without_consent_or_ids_is_explicit(h: Harness) -> None:
    acc = synced(h, {"ads": sync_tree()["ads"]})
    calls: list[httpx.Request] = []
    h.site = fake_apis(calls)
    c = h.client.post(
        "/api/v1/clients",
        json={
            "name": "X",
            "website": "https://www.gulus.example",
            "profile": {"ads_account_id": acc, "ga4_property_id": "123456789"},
        },
    ).json()
    r = h.client.post("/api/v1/site-audits", json={"client_id": c["id"], "measurement": True})
    m = h.client.get(f"/api/v1/site-audits/{r.json()['id']}").json()["measurement"]
    assert m["ga4"] is None
    assert m["ga4_error"] == "scope_missing"
    assert calls == []  # no API call without the user's consent

    c2 = h.client.post(
        "/api/v1/clients", json={"name": "Y", "website": "https://www.gulus.example"}
    ).json()
    r = h.client.post("/api/v1/site-audits", json={"client_id": c2["id"], "measurement": True})
    assert (
        h.client.get(f"/api/v1/site-audits/{r.json()['id']}").json()["measurement"]["skipped"]
        == "no_ids"
    )


def test_granular_consent_only_analytics(h: Harness) -> None:
    ready(h)
    conn_id = h.client.get("/api/v1/google/connections").json()[0]["id"]
    done = add_measurement(h, conn_id, f"{BASE} {ANALYTICS_SCOPE}")  # Tag Manager unticked
    assert done["status"] == "completed"
    granted = connection(h, conn_id)["granted_scopes"]
    assert ANALYTICS_SCOPE in granted
    assert TAGMANAGER_SCOPE not in granted


def test_measurement_rules() -> None:
    ctx = MeasurementContext("2222222222", 500, True)
    m: dict[str, Any] = {
        "gtm_container_id": "GTM-X",
        "ga4": {
            "property_id": "1",
            "key_events": [{"event_name": "generate_lead"}],
            "ads_links": [{"customer_id": "2222222222", "manager": False}],
            "traffic": {"rows_complete": True, "google_cpc_sessions": 0, "sessions": 90},
        },
        "gtm": {"public_id": "GTM-X", "live": {"tags": [{"type": "html", "paused": False}]}},
    }
    assert [f.rule_id for f in evaluate_measurement(m, ctx)] == ["MSR-003", "MSR-006"]
    m["ga4"]["traffic"]["google_cpc_sessions"] = 12
    m["gtm"]["live"]["tags"].append({"type": "awct", "paused": False})
    assert evaluate_measurement(m, ctx) == []
    # A manager-level link may cover this account: no MSR-001 guess.
    m["ga4"]["ads_links"] = [{"customer_id": "1111111111", "manager": True}]
    assert evaluate_measurement(m, ctx) == []
    assert [
        f.rule_id
        for f in evaluate_measurement(
            {"gtm_container_id": "GTM-X", "gtm_error": "no_live_version"}, ctx
        )
    ] == ["MSR-005"]
    # Too few Ads clicks or an incomplete report: no MSR-003.
    m["ga4"]["traffic"]["google_cpc_sessions"] = 0
    assert evaluate_measurement(m, MeasurementContext("2222222222", 99, True)) == []


def test_google_error_codes() -> None:
    def resp(status: int, body: dict[str, Any]) -> httpx.Response:
        return httpx.Response(status, json=body)

    disabled = {
        "error": {"status": "PERMISSION_DENIED", "details": [{"reason": "SERVICE_DISABLED"}]}
    }
    assert _error_code(resp(403, disabled)) == "api_disabled"
    assert _error_code(resp(403, {"error": {"status": "PERMISSION_DENIED"}})) == "permission_denied"
    assert _error_code(resp(429, {})) == "quota_exceeded"
    assert _error_code(resp(403, {"error": {"errors": [{"reason": "rateLimitExceeded"}]}})) == (
        "quota_exceeded"
    )
    assert _error_code(resp(404, {})) == "not_found"
    assert _error_code(httpx.Response(500, text="<html>")) == "http_500"
