"""Phase 2: Google OAuth flow, connection health and account discovery.

Google is replaced by an in-process fake (httpx.MockTransport) and a fake
Ads gateway, so no network access or real credentials are needed. The loopback
redirect is real: the fake browser makes an actual HTTP request to it.
"""

from __future__ import annotations

import json
import logging
import secrets
import threading
import time
import urllib.error
import urllib.request
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import parse_qs, urlencode, urlsplit

import httpx
import pytest
from fastapi.testclient import TestClient

from tests.conftest import TOKEN
from webyuz_backend.app import bootstrap_database, create_app
from webyuz_backend.config import Settings
from webyuz_backend.integrations.google_ads.gateway import (
    AdsCredentials,
    AdsError,
    ClientNode,
    CustomerInfo,
    normalize_customer_id,
)
from webyuz_backend.integrations.google_auth.oauth import ADWORDS_SCOPE, OAuthEndpoints
from webyuz_backend.integrations.google_auth.pkce import challenge_s256
from webyuz_backend.integrations.google_auth.runtime import GoogleRuntime
from webyuz_backend.vault.store import InMemorySecretStore

CLIENT_ID = "123456789012-abcdefghijklmnopqrstuvwxyz012345.apps.googleusercontent.com"
CLIENT_SECRET = "GOCSPX-fakeclientsecret0123"  # nosec B105 (fake)
DEV_TOKEN = "AbCdEfGhIjKlMnOpQrStUv"  # nosec B105 (fake)
ENDPOINTS = OAuthEndpoints(
    auth_url="https://auth.fake/o/oauth2/v2/auth",
    token_url="https://auth.fake/token",  # nosec B106 (fake URL)
    revoke_url="https://auth.fake/revoke",
    userinfo_url="https://auth.fake/userinfo",
)
SERVICE = "WebYuzAdsIntelligence"


@dataclass
class FakeGoogle:
    """Fake OAuth server. Remembers issued codes and the PKCE challenge."""

    subject: str = "1000001"
    email: str = "ajans@example.com"
    grant_scopes: str = f"openid https://www.googleapis.com/auth/userinfo.email {ADWORDS_SCOPE}"
    refresh_error: str | None = None
    issue_refresh_token: bool = True
    challenges: dict[str, str] = field(default_factory=dict)
    refresh_tokens: set[str] = field(default_factory=set)
    revoked: list[str] = field(default_factory=list)
    last_auth_params: dict[str, str] = field(default_factory=dict)

    def authorize(self, url: str) -> tuple[str, str, str]:
        q = {k: v[0] for k, v in parse_qs(urlsplit(url).query).items()}
        self.last_auth_params = q
        code = secrets.token_urlsafe(8)
        self.challenges[code] = q["code_challenge"]
        return q["redirect_uri"], q["state"], code

    def handler(self, request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        form = {k: v[0] for k, v in parse_qs(request.content.decode()).items()}
        if url == ENDPOINTS.token_url:
            assert form["client_id"] == CLIENT_ID
            assert form["client_secret"] == CLIENT_SECRET
            if form["grant_type"] == "authorization_code":
                challenge = self.challenges.pop(form["code"], None)
                if challenge is None or challenge_s256(form["code_verifier"]) != challenge:
                    return httpx.Response(400, json={"error": "invalid_grant"})
                body: dict[str, Any] = {
                    "access_token": "ya29.fake-" + secrets.token_hex(4),
                    "expires_in": 3599,
                    "scope": self.grant_scopes,
                    "token_type": "Bearer",
                }
                if self.issue_refresh_token:
                    rt = "1//fake-refresh-" + secrets.token_hex(8)
                    self.refresh_tokens.add(rt)
                    body["refresh_token"] = rt
                return httpx.Response(200, json=body)
            if form["grant_type"] == "refresh_token":
                if self.refresh_error or form["refresh_token"] not in self.refresh_tokens:
                    return httpx.Response(
                        400, json={"error": self.refresh_error or "invalid_grant"}
                    )
                return httpx.Response(
                    200,
                    json={"access_token": "ya29.x", "expires_in": 3599, "scope": self.grant_scopes},
                )
        if url == ENDPOINTS.revoke_url:
            self.revoked.append(form["token"])
            self.refresh_tokens.discard(form["token"])
            return httpx.Response(200)
        if url == ENDPOINTS.userinfo_url:
            assert request.headers["Authorization"].startswith("Bearer ya29.")
            return httpx.Response(
                200, json={"sub": self.subject, "email": self.email, "email_verified": True}
            )
        return httpx.Response(404)


class FakeGateway:
    def __init__(self, tree: dict[str, Any], fail: set[str] | None = None) -> None:
        self.tree = tree
        self.fail = fail or set()
        self._ops = 0

    @property
    def operations_used(self) -> int:
        return self._ops

    def list_accessible_customers(self) -> list[str]:
        self._ops += 1
        if "__list__" in self.fail:
            raise AdsError("authentication_error:OAUTH_TOKEN_REVOKED", needs_reauth=True)
        return list(self.tree["accessible"])

    def get_customer(self, customer_id: str) -> CustomerInfo:
        self._ops += 1
        if customer_id in self.fail:
            raise AdsError("authorization_error:CUSTOMER_NOT_ENABLED")
        info: CustomerInfo = self.tree["customers"][customer_id]
        return info

    def list_customer_clients(self, manager_id: str) -> list[ClientNode]:
        self._ops += 1
        nodes: list[ClientNode] = self.tree["clients"].get(manager_id, [])
        return nodes


def cust(cid: str, name: str, *, manager: bool = False) -> CustomerInfo:
    return CustomerInfo(cid, name, "TRY", "Europe/Istanbul", manager, False, "ENABLED")


TREE: dict[str, Any] = {
    "accessible": ["1111111111", "2222222222"],
    "customers": {
        "1111111111": cust("1111111111", "Ajans MCC", manager=True),
        "2222222222": cust("2222222222", "Diş Kliniği"),
    },
    "clients": {
        "1111111111": [
            ClientNode(cust("1111111111", "Ajans MCC", manager=True), 0),
            ClientNode(cust("2222222222", "Diş Kliniği"), 1),
            ClientNode(cust("3333333333", "Avukatlık Bürosu"), 1),
            ClientNode(cust("4444444444", "Gizli Hesap"), 2, hidden=True),
        ]
    },
}


@dataclass
class Harness:
    client: TestClient
    google: FakeGoogle
    store: InMemorySecretStore
    settings: Settings
    runtime: GoogleRuntime
    gateways: list[FakeGateway]
    browser: Callable[[str], bool] | None = None
    tree: dict[str, Any] = field(default_factory=lambda: TREE)
    fail: set[str] = field(default_factory=set)


@pytest.fixture
def h(settings: Settings, store: InMemorySecretStore) -> Iterator[Harness]:
    google = FakeGoogle()
    gateways: list[FakeGateway] = []
    holder: dict[str, Harness] = {}

    def open_browser(url: str) -> bool:
        hh = holder["h"]
        return hh.browser(url) if hh.browser else False

    def gateway_factory(creds: AdsCredentials) -> FakeGateway:
        assert creds.developer_token == DEV_TOKEN
        assert creds.refresh_token in google.refresh_tokens
        gw = FakeGateway(holder["h"].tree, holder["h"].fail)
        gateways.append(gw)
        return gw

    runtime = GoogleRuntime(
        endpoints=ENDPOINTS,
        http_factory=lambda: httpx.Client(transport=httpx.MockTransport(google.handler)),
        open_browser=open_browser,
        gateway_factory=gateway_factory,
        authorization_timeout_s=5.0,
    )
    engine = bootstrap_database(settings)
    app = create_app(
        settings, token=TOKEN, port=0, engine=engine, secret_store=store, google_runtime=runtime
    )
    with TestClient(app, headers={"Authorization": f"Bearer {TOKEN}"}) as c:
        harness = Harness(c, google, store, settings, runtime, gateways)
        holder["h"] = harness
        yield harness
    runtime.flows.cancel_all()
    engine.dispose()


def configure(h: Harness, *, dev_token: bool = True) -> None:
    for kind, value in (
        ("google_oauth_client_id", CLIENT_ID),
        ("google_oauth_client_secret", CLIENT_SECRET),
    ) + ((("google_ads_developer_token", DEV_TOKEN),) if dev_token else ()):
        assert h.client.put(f"/api/v1/credentials/{kind}", json={"value": value}).status_code == 204


def hit(url: str) -> tuple[int, str]:
    try:
        with urllib.request.urlopen(url, timeout=5) as r:  # noqa: S310  # nosec B310 (loopback)
            return r.status, r.read().decode()
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode()


def browser_that(h: Harness, mutate: Callable[[dict[str, str]], None] | None = None) -> None:
    """A fake browser: 'user consents' and Google redirects to the loopback."""

    def go(url: str) -> bool:
        redirect, state, code = h.google.authorize(url)
        params = {"state": state, "code": code}
        if mutate:
            mutate(params)
        target = f"{redirect}?{urlencode(params)}"
        threading.Thread(target=hit, args=(target,), daemon=True).start()
        return True

    h.browser = go


def wait_flow(h: Harness, flow_id: str) -> dict[str, Any]:
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        body: dict[str, Any] = h.client.get(
            f"/api/v1/google/connections/authorize/{flow_id}"
        ).json()
        if body["status"] != "pending":
            return body
        time.sleep(0.05)
    raise AssertionError("flow did not finish")


def connect(h: Harness) -> str:
    browser_that(h)
    r = h.client.post("/api/v1/google/connections/authorize")
    assert r.status_code == 201, r.text
    done = wait_flow(h, r.json()["flow_id"])
    assert done["status"] == "completed", done
    cid: str = done["connection_id"]
    return cid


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
