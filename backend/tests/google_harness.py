"""Shared fakes for Google tests.

Google is replaced by an in-process fake (httpx.MockTransport) and a fake
Ads gateway, so no network access or real credentials are needed. The loopback
redirect is real: the fake browser makes an actual HTTP request to it.
"""

from __future__ import annotations

import secrets
import threading
import time
import urllib.error
import urllib.request
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from datetime import date
from typing import Any
from urllib.parse import parse_qs, urlencode, urlsplit

import httpx
import pytest
from fastapi.testclient import TestClient

from tests.conftest import TOKEN
from webyuz_backend.app import bootstrap_database, create_app
from webyuz_backend.config import Settings
from webyuz_backend.integrations.google_ads.gateway import (
    AdDayRow,
    AdGroupRow,
    AdRow,
    AdsCredentials,
    AdsError,
    CampaignDayRow,
    CampaignRow,
    ClientNode,
    ConversionActionRow,
    CustomerInfo,
    InvalidClickDayRow,
    KeywordDayRow,
    KeywordRow,
    LocationDayRow,
    SearchTermDayRow,
    SegmentDayRow,
)
from webyuz_backend.integrations.google_ads.mutations import KeywordState, NegativeKeyword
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
        self.calls: list[tuple[Any, ...]] = []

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

    def _maybe_fail(self, what: str) -> None:
        queue: list[AdsError] = self.tree.get("fail_queue", {}).get(what, [])
        if queue:
            raise queue.pop(0)

    def list_campaigns(self, customer_id: str, login_customer_id: str | None) -> list[CampaignRow]:
        self._ops += 1
        self.calls.append(("campaigns", customer_id, login_customer_id))
        self._maybe_fail("campaigns")
        rows: list[CampaignRow] = self.tree.get("campaigns", {}).get(customer_id, [])
        return rows

    def list_ad_groups(self, customer_id: str, login_customer_id: str | None) -> list[AdGroupRow]:
        self._ops += 1
        rows: list[AdGroupRow] = self.tree.get("ad_groups", {}).get(customer_id, [])
        return rows

    def list_keywords(self, customer_id: str, login_customer_id: str | None) -> list[KeywordRow]:
        self._ops += 1
        rows: list[KeywordRow] = self.tree.get("keywords", {}).get(customer_id, [])
        return rows

    def keyword_daily_metrics(
        self, customer_id: str, login_customer_id: str | None, date_from: date, date_to: date
    ) -> list[KeywordDayRow]:
        self._ops += 1
        rows: list[KeywordDayRow] = self.tree.get("keyword_days", {}).get(customer_id, [])
        return [r for r in rows if date_from <= r.date <= date_to]

    def search_term_daily_metrics(
        self, customer_id: str, login_customer_id: str | None, date_from: date, date_to: date
    ) -> list[SearchTermDayRow]:
        self._ops += 1
        rows: list[SearchTermDayRow] = self.tree.get("term_days", {}).get(customer_id, [])
        return [r for r in rows if date_from <= r.date <= date_to]

    def list_ads(self, customer_id: str, login_customer_id: str | None) -> list[AdRow]:
        self._ops += 1
        rows: list[AdRow] = self.tree.get("ads", {}).get(customer_id, [])
        return rows

    def ad_daily_metrics(
        self, customer_id: str, login_customer_id: str | None, date_from: date, date_to: date
    ) -> list[AdDayRow]:
        self._ops += 1
        rows: list[AdDayRow] = self.tree.get("ad_days", {}).get(customer_id, [])
        return [r for r in rows if date_from <= r.date <= date_to]

    def list_conversion_actions(
        self, customer_id: str, login_customer_id: str | None
    ) -> list[ConversionActionRow]:
        self._ops += 1
        rows: list[ConversionActionRow] = self.tree.get("conversion_actions", {}).get(
            customer_id, []
        )
        return rows

    def segment_daily_metrics(
        self, customer_id: str, login_customer_id: str | None, date_from: date, date_to: date
    ) -> list[SegmentDayRow]:
        self._ops += 1
        rows: list[SegmentDayRow] = self.tree.get("segment_days", {}).get(customer_id, [])
        return [r for r in rows if date_from <= r.date <= date_to]

    def location_daily_metrics(
        self, customer_id: str, login_customer_id: str | None, date_from: date, date_to: date
    ) -> list[LocationDayRow]:
        self._ops += 2
        rows: list[LocationDayRow] = self.tree.get("location_days", {}).get(customer_id, [])
        return [r for r in rows if date_from <= r.date <= date_to]

    def invalid_click_daily_metrics(
        self, customer_id: str, login_customer_id: str | None, date_from: date, date_to: date
    ) -> list[InvalidClickDayRow]:
        self._ops += 1
        self._maybe_fail("invalid_clicks")
        rows: list[InvalidClickDayRow] = self.tree.get("invalid_days", {}).get(customer_id, [])
        return [r for r in rows if date_from <= r.date <= date_to]

    def campaign_daily_metrics(
        self, customer_id: str, login_customer_id: str | None, date_from: date, date_to: date
    ) -> list[CampaignDayRow]:
        self._ops += 1
        self.calls.append(("metrics", customer_id, login_customer_id, date_from, date_to))
        rows: list[CampaignDayRow] = self.tree.get("metrics", {}).get(customer_id, [])
        return [r for r in rows if date_from <= r.date <= date_to]


@dataclass
class FakeAdsLive:
    """The 'real' Google Ads state that the fake mutator reads and changes.

    Keyword and campaign statuses start from the sync tree; changes are kept here.
    """

    tree: dict[str, Any]
    keyword_status: dict[tuple[str, str, str], str] = field(default_factory=dict)
    campaign_status: dict[tuple[str, str], str | None] = field(default_factory=dict)
    negatives: dict[tuple[str, str], list[NegativeKeyword]] = field(default_factory=dict)
    # (method, customer_id, args..., validate_only)
    calls: list[tuple[Any, ...]] = field(default_factory=list)
    # method name -> errors to raise, in order (only on real, non-validate calls when
    # the key ends with ":apply")
    fail: dict[str, list[Exception]] = field(default_factory=dict)
    _next_id: int = 900

    def _maybe_fail(self, key: str) -> None:
        queue = self.fail.get(key, [])
        if queue:
            raise queue.pop(0)


class FakeMutator:
    def __init__(self, live: FakeAdsLive) -> None:
        self.live = live
        self._ops = 0

    @property
    def operations_used(self) -> int:
        return self._ops

    def keyword_state(
        self, customer_id: str, login: str | None, ad_group_id: str, criterion_id: str
    ) -> KeywordState | None:
        self._ops += 1
        self.live._maybe_fail("keyword_state")
        for k in self.live.tree.get("keywords", {}).get(customer_id, []):
            if k.ad_group_id == ad_group_id and k.criterion_id == criterion_id:
                status = self.live.keyword_status.get(
                    (customer_id, ad_group_id, criterion_id), k.status
                )
                return KeywordState(status, k.text, k.match_type)
        return None

    def campaign_status(self, customer_id: str, login: str | None, campaign_id: str) -> str | None:
        self._ops += 1
        key = (customer_id, campaign_id)
        if key in self.live.campaign_status:
            return self.live.campaign_status[key]
        for c in self.live.tree.get("campaigns", {}).get(customer_id, []):
            if c.campaign_id == campaign_id:
                return str(c.status)
        return None

    def campaign_negatives(
        self, customer_id: str, login: str | None, campaign_id: str
    ) -> list[NegativeKeyword]:
        self._ops += 1
        return list(self.live.negatives.get((customer_id, campaign_id), []))

    def set_keyword_status(
        self,
        customer_id: str,
        login: str | None,
        ad_group_id: str,
        criterion_id: str,
        status: str,
        *,
        validate_only: bool,
    ) -> str:
        self._ops += 1
        self.live.calls.append(
            ("set_keyword_status", customer_id, ad_group_id, criterion_id, status, validate_only)
        )
        self.live._maybe_fail("set_keyword_status" + ("" if validate_only else ":apply"))
        if not validate_only:
            self.live.keyword_status[(customer_id, ad_group_id, criterion_id)] = status
        return f"customers/{customer_id}/adGroupCriteria/{ad_group_id}~{criterion_id}"

    def add_campaign_negative(
        self,
        customer_id: str,
        login: str | None,
        campaign_id: str,
        text: str,
        match_type: str,
        *,
        validate_only: bool,
    ) -> str:
        self._ops += 1
        self.live.calls.append(
            ("add_campaign_negative", customer_id, campaign_id, text, match_type, validate_only)
        )
        self.live._maybe_fail("add_campaign_negative" + ("" if validate_only else ":apply"))
        if validate_only:
            return ""
        self.live._next_id += 1
        rn = f"customers/{customer_id}/campaignCriteria/{campaign_id}~{self.live._next_id}"
        self.live.negatives.setdefault((customer_id, campaign_id), []).append(
            NegativeKeyword(rn, text, match_type)
        )
        return rn

    def remove_campaign_criterion(
        self, customer_id: str, login: str | None, resource_name: str, *, validate_only: bool
    ) -> str:
        self._ops += 1
        self.live.calls.append(
            ("remove_campaign_criterion", customer_id, resource_name, validate_only)
        )
        if not validate_only:
            for negs in self.live.negatives.values():
                negs[:] = [n for n in negs if n.resource_name != resource_name]
        return resource_name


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


def _site_handler(holder: dict[str, Harness]) -> Callable[[httpx.Request], httpx.Response]:
    def handle(request: httpx.Request) -> httpx.Response:
        site = holder["h"].site
        if site is None:
            raise AssertionError("a test reached the web without a fake site")
        return site(request)

    return handle


def _ai_factory(holder: dict[str, Harness]) -> Callable[[str], Any]:
    def make(key: str) -> Any:
        factory = holder["h"].ai_factory
        if factory is None:
            raise AssertionError("a test reached the AI provider without a fake")
        return factory(key)

    return make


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
    # Builds the AI provider from the vault key (tests set a fake; no network).
    ai_factory: Callable[[str], Any] | None = None
    live: FakeAdsLive | None = None
    # Serves the "internet" for the web site audit (httpx MockTransport handler).
    site: Callable[[httpx.Request], httpx.Response] | None = None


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

    def mutator_factory(creds: AdsCredentials) -> FakeMutator:
        assert creds.developer_token == DEV_TOKEN
        hh = holder["h"]
        if hh.live is None:
            hh.live = FakeAdsLive(hh.tree)
        return FakeMutator(hh.live)

    runtime = GoogleRuntime(
        endpoints=ENDPOINTS,
        http_factory=lambda: httpx.Client(transport=httpx.MockTransport(google.handler)),
        open_browser=open_browser,
        gateway_factory=gateway_factory,
        mutator_factory=mutator_factory,
        authorization_timeout_s=5.0,
    )
    engine = bootstrap_database(settings)
    app = create_app(
        settings,
        token=TOKEN,
        port=0,
        engine=engine,
        secret_store=store,
        google_runtime=runtime,
        sync_inline=True,
        ai_provider_factory=_ai_factory(holder),
        site_http_factory=lambda: httpx.Client(
            transport=httpx.MockTransport(_site_handler(holder)), follow_redirects=False
        ),
        site_sleep=lambda _s: None,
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
