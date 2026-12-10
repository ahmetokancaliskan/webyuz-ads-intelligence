"""Phase 2: Google OAuth flow, connection health and account discovery."""

from __future__ import annotations

import json
import logging
import urllib.error
import urllib.request
from urllib.parse import urlencode

import httpx
import pytest
from fastapi.testclient import TestClient

from tests.conftest import TOKEN
from tests.google_harness import (
    ENDPOINTS,
    SERVICE,
    TREE,
    Harness,
    browser_that,
    configure,
    connect,
    hit,
    wait_flow,
)
from webyuz_backend.app import bootstrap_database, create_app
from webyuz_backend.config import Settings
from webyuz_backend.integrations.google_ads.gateway import normalize_customer_id
from webyuz_backend.integrations.google_auth.oauth import ADWORDS_SCOPE
from webyuz_backend.integrations.google_auth.pkce import challenge_s256

# ---------------------------------------------------------------- pkce / ids


def test_pkce_rfc7636_vector() -> None:
    assert (
        challenge_s256("dBjftJeZ4CVP-mB92K27uhbUJU1p1r_wW1gFWFOEjXk")
        == "E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw-cM"
    )


def test_normalize_customer_id() -> None:
    assert normalize_customer_id("customers/1234567890") == "1234567890"
    assert normalize_customer_id("123-456-7890") == "1234567890"
    with pytest.raises(ValueError, match="invalid customer id"):
        normalize_customer_id("customers/abc")


# ------------------------------------------------------------- authorization


def test_authorize_requires_oauth_client(h: Harness) -> None:
    r = h.client.post("/api/v1/google/connections/authorize")
    assert r.status_code == 409
    assert r.json()["error"]["code"] == "oauth_client_not_configured"


def test_full_authorization_flow(h: Harness, caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.DEBUG)
    configure(h)
    connection_id = connect(h)

    p = h.google.last_auth_params
    assert p["code_challenge_method"] == "S256"
    assert p["access_type"] == "offline"
    assert p["response_type"] == "code"
    assert ADWORDS_SCOPE in p["scope"].split()
    assert p["redirect_uri"].startswith("http://127.0.0.1:")
    assert "client_secret" not in p

    conns = h.client.get("/api/v1/google/connections").json()
    assert len(conns) == 1
    assert conns[0]["id"] == connection_id
    assert conns[0]["email"] == "ajans@example.com"
    assert conns[0]["status"] == "active"

    (rt,) = h.google.refresh_tokens
    assert h.store.get(SERVICE, f"connection:{connection_id}:refresh_token") == rt
    for f in h.settings.data_dir.glob("webyuz.db*"):
        assert rt.encode() not in f.read_bytes()
    assert rt not in caplog.text
    assert "ya29." not in caplog.text
    assert "fake-refresh" not in h.client.get("/api/v1/google/connections").text


def test_reauthorizing_same_account_does_not_duplicate(h: Harness) -> None:
    configure(h)
    first = connect(h)
    second = connect(h)
    assert first == second
    assert len(h.client.get("/api/v1/google/connections").json()) == 1
    # The previous token is overwritten, never revoked (revoking kills the whole grant).
    assert h.google.revoked == []
    assert h.store.get(SERVICE, f"connection:{first}:refresh_token") in h.google.refresh_tokens


def test_second_google_account_is_separate(h: Harness) -> None:
    configure(h)
    connect(h)
    h.google.subject, h.google.email = "2000002", "musteri@example.com"
    connect(h)
    emails = sorted(c["email"] for c in h.client.get("/api/v1/google/connections").json())
    assert emails == ["ajans@example.com", "musteri@example.com"]


def test_state_mismatch_is_rejected(h: Harness) -> None:
    configure(h)
    browser_that(h, lambda p: p.update(state="forged"))
    flow_id = h.client.post("/api/v1/google/connections/authorize").json()["flow_id"]
    done = wait_flow(h, flow_id)
    assert done == {
        "flow_id": flow_id,
        "status": "failed",
        "error_code": "state_mismatch",
        "connection_id": None,
    }
    assert h.client.get("/api/v1/google/connections").json() == []


def test_user_denies_consent(h: Harness) -> None:
    configure(h)

    def deny(p: dict[str, str]) -> None:
        del p["code"]
        p["error"] = "access_denied"

    browser_that(h, deny)
    flow_id = h.client.post("/api/v1/google/connections/authorize").json()["flow_id"]
    assert wait_flow(h, flow_id)["error_code"] == "access_denied"


def test_missing_adwords_scope_is_rejected_and_revoked(h: Harness) -> None:
    configure(h)
    h.google.grant_scopes = "openid email"
    browser_that(h)
    flow_id = h.client.post("/api/v1/google/connections/authorize").json()["flow_id"]
    assert wait_flow(h, flow_id)["error_code"] == "scope_not_granted"
    assert len(h.google.revoked) == 1
    assert h.client.get("/api/v1/google/connections").json() == []


def test_no_refresh_token(h: Harness) -> None:
    configure(h)
    h.google.issue_refresh_token = False
    browser_that(h)
    flow_id = h.client.post("/api/v1/google/connections/authorize").json()["flow_id"]
    assert wait_flow(h, flow_id)["error_code"] == "no_refresh_token"


def test_cancel_flow_and_browser_fallback(h: Harness) -> None:
    configure(h)
    r = h.client.post("/api/v1/google/connections/authorize").json()
    assert r["browser_opened"] is False  # UI then shows the link
    assert r["authorization_url"].startswith(ENDPOINTS.auth_url)
    redirect = h.google.authorize(r["authorization_url"])[0]
    url = f"/api/v1/google/connections/authorize/{r['flow_id']}"
    assert h.client.delete(url).status_code == 204
    assert wait_flow(h, r["flow_id"])["status"] == "cancelled"
    with pytest.raises(urllib.error.URLError):
        urllib.request.urlopen(redirect, timeout=2)  # noqa: S310  # nosec B310 (loopback closed)


def test_new_flow_supersedes_pending_one(h: Harness) -> None:
    configure(h)
    first = h.client.post("/api/v1/google/connections/authorize").json()["flow_id"]
    h.client.post("/api/v1/google/connections/authorize")
    body = h.client.get(f"/api/v1/google/connections/authorize/{first}").json()
    assert body["status"] == "cancelled"
    assert body["error_code"] == "superseded"


def test_loopback_ignores_other_paths_and_does_not_reflect_input(h: Harness) -> None:
    configure(h)
    r = h.client.post("/api/v1/google/connections/authorize").json()
    redirect = h.google.authorize(r["authorization_url"])[0]
    base = redirect.rsplit("/", 2)[0]
    assert hit(base + "/favicon.ico")[0] == 404
    evil = urlencode({"state": "x", "error": "<script>alert(1)</script>"})
    status, body = hit(f"{redirect}?{evil}")
    assert status == 200
    assert "<script>" not in body
    assert wait_flow(h, r["flow_id"])["error_code"] == "state_mismatch"


def test_authorize_without_vault(settings: Settings) -> None:
    engine = bootstrap_database(settings)
    app = create_app(settings, token=TOKEN, port=0, engine=engine, secret_store=None)
    with TestClient(app, headers={"Authorization": f"Bearer {TOKEN}"}) as c:
        r = c.post("/api/v1/google/connections/authorize")
        assert r.status_code == 503
        assert r.json()["error"]["code"] == "secure_store_unavailable"
    engine.dispose()


# -------------------------------------------------------------------- health


def test_check_active_and_invalid_grant(h: Harness) -> None:
    configure(h)
    cid = connect(h)
    ok = h.client.post(f"/api/v1/google/connections/{cid}/check").json()
    assert ok["status"] == "active"
    assert ok["last_checked_at"] is not None

    h.google.refresh_error = "invalid_grant"
    bad = h.client.post(f"/api/v1/google/connections/{cid}/check").json()
    assert bad["status"] == "needs_reauth"
    assert bad["last_error_code"] == "invalid_grant"
    log = h.client.get("/api/v1/maintenance/audit-log").json()
    assert any(e["action"] == "google_connection.needs_reauth" for e in log)

    # Re-authorising the same Google account heals the connection.
    h.google.refresh_error = None
    assert connect(h) == cid
    assert h.client.post(f"/api/v1/google/connections/{cid}/check").json()["status"] == "active"


def test_check_network_error_is_not_reauth(h: Harness) -> None:
    configure(h)
    cid = connect(h)

    def boom() -> httpx.Client:
        def handler(_: httpx.Request) -> httpx.Response:
            raise httpx.ConnectError("offline")

        return httpx.Client(transport=httpx.MockTransport(handler))

    h.runtime.http_factory = boom
    body = h.client.post(f"/api/v1/google/connections/{cid}/check").json()
    assert body["status"] == "error"
    assert body["last_error_code"] == "network_error"


def test_unknown_connection(h: Harness) -> None:
    configure(h)
    assert h.client.post("/api/v1/google/connections/nope/check").status_code == 404


# ------------------------------------------------------------------- removal


def test_remove_revokes_and_clears_vault(h: Harness) -> None:
    configure(h)
    cid = connect(h)
    (rt,) = h.google.refresh_tokens
    r = h.client.delete(f"/api/v1/google/connections/{cid}")
    assert r.status_code == 200
    assert r.json() == {"revoked": True}
    assert h.google.revoked == [rt]
    assert h.store.get(SERVICE, f"connection:{cid}:refresh_token") is None
    assert h.client.get("/api/v1/google/connections").json() == []


# ----------------------------------------------------------------- discovery


def test_discovery_requires_developer_token(h: Harness) -> None:
    configure(h, dev_token=False)
    cid = connect(h)
    r = h.client.post(f"/api/v1/google/connections/{cid}/discover")
    assert r.status_code == 409
    assert r.json()["error"]["code"] == "developer_token_not_configured"


def test_discovery_builds_hierarchy_and_dedupes(h: Harness) -> None:
    configure(h)
    cid = connect(h)
    r = h.client.post(f"/api/v1/google/connections/{cid}/discover")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["accessible"] == 2
    assert body["accounts_total"] == 4
    assert body["new_accounts"] == 4
    assert body["failed"] == []
    assert body["operations_used"] == 1 + 2 + 1

    accounts = {a["customer_id"]: a for a in h.client.get("/api/v1/google/ads-accounts").json()}
    assert set(accounts) == {"1111111111", "2222222222", "3333333333", "4444444444"}
    assert accounts["1111111111"]["is_manager"] is True
    # Directly accessible AND reachable through the manager: two paths, one account.
    paths = {p["login_customer_id"] for p in accounts["2222222222"]["access"]}
    assert paths == {None, "1111111111"}
    assert [p["login_customer_id"] for p in accounts["3333333333"]["access"]] == ["1111111111"]
    assert accounts["4444444444"]["access"][0]["hidden"] is True
    assert accounts["2222222222"]["currency_code"] == "TRY"

    conns = h.client.get("/api/v1/google/connections").json()
    assert conns[0]["account_count"] == 4
    assert conns[0]["last_discovered_at"] is not None

    # Idempotent: a second run creates nothing new.
    again = h.client.post(f"/api/v1/google/connections/{cid}/discover").json()
    assert again["new_accounts"] == 0
    assert again["removed_paths"] == 0
    assert len(h.client.get("/api/v1/google/ads-accounts").json()) == 4


def test_discovery_prunes_lost_access_only_when_complete(h: Harness) -> None:
    configure(h)
    cid = connect(h)
    h.client.post(f"/api/v1/google/connections/{cid}/discover")

    smaller = json.loads(json.dumps({"accessible": ["2222222222"]}))
    h.tree = {**TREE, **smaller}
    # Partial failure: nothing may be pruned.
    h.fail = {"2222222222"}
    partial = h.client.post(f"/api/v1/google/connections/{cid}/discover").json()
    assert partial["failed"] == [
        {"customer_id": "2222222222", "error_code": "authorization_error:CUSTOMER_NOT_ENABLED"}
    ]
    assert partial["removed_paths"] == 0
    assert h.client.get("/api/v1/google/connections").json()[0]["last_error_code"] == (
        "partial_discovery"
    )

    h.fail = set()
    full = h.client.post(f"/api/v1/google/connections/{cid}/discover").json()
    assert full["removed_paths"] == 4  # MCC paths to 1111, 2222, 3333, 4444
    accounts = {a["customer_id"]: a for a in h.client.get("/api/v1/google/ads-accounts").json()}
    assert [p["login_customer_id"] for p in accounts["2222222222"]["access"]] == [None]
    assert accounts["3333333333"]["access"] == []


def test_discovery_auth_failure_marks_needs_reauth(h: Harness) -> None:
    configure(h)
    cid = connect(h)
    h.fail = {"__list__"}
    r = h.client.post(f"/api/v1/google/connections/{cid}/discover")
    assert r.status_code == 400
    assert r.json()["error"]["code"] == "ads:authentication_error:OAUTH_TOKEN_REVOKED"
    conn = h.client.get("/api/v1/google/connections").json()[0]
    assert conn["status"] == "needs_reauth"


def test_removing_connection_drops_its_paths_but_keeps_accounts(h: Harness) -> None:
    configure(h)
    cid = connect(h)
    h.client.post(f"/api/v1/google/connections/{cid}/discover")
    h.client.delete(f"/api/v1/google/connections/{cid}")
    accounts = h.client.get("/api/v1/google/ads-accounts").json()
    assert len(accounts) == 4
    assert all(a["access"] == [] for a in accounts)
