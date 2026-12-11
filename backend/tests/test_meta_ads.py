"""Meta Ads read-only module (Phase 8, ADR-030)."""

from __future__ import annotations

import json
import logging
from collections.abc import Iterator
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from tests.conftest import TOKEN
from webyuz_backend.app import bootstrap_database, create_app
from webyuz_backend.config import Settings
from webyuz_backend.integrations.meta_ads.client import API_VERSION, MetaGraphClient, classify
from webyuz_backend.integrations.meta_ads.gateway import (
    MetaAdAccountRow,
    MetaApiError,
    MetaCampaignRow,
    MetaIdentity,
    MetaInsightRow,
)
from webyuz_backend.logging_setup import configure_logging
from webyuz_backend.security.redaction import redact_text
from webyuz_backend.services.meta_ads import (
    account_today,
    budget_to_micros,
    spend_to_micros,
)
from webyuz_backend.vault.store import InMemorySecretStore

META_TOKEN = "EAAB" + "x" * 60
BASE = "/api/v1/meta"


# -- pure helpers -----------------------------------------------------------------


def test_budget_offsets() -> None:
    assert budget_to_micros(2000, "USD") == 20_000_000  # 2000 cents = 20 USD
    assert budget_to_micros(15000, "TRY") == 150_000_000
    assert budget_to_micros(500, "JPY") == 500_000_000  # offset 1: whole yen
    assert budget_to_micros(None, "TRY") is None
    assert budget_to_micros(100, None) is None


def test_spend_to_micros() -> None:
    assert spend_to_micros("12.345678") == 12_345_678
    assert spend_to_micros("0.0000005") == 1
    assert spend_to_micros("abc") == 0
    assert spend_to_micros("-3") == 0
    assert spend_to_micros("NaN") == 0


def test_account_today_uses_account_time_zone() -> None:
    now = datetime.fromisoformat("2026-12-11T22:30:00+00:00")
    assert account_today("Europe/Istanbul", now) == date(2026, 12, 12)
    assert account_today("America/Los_Angeles", now) == date(2026, 12, 11)
    assert account_today("Not/AZone", now) == date(2026, 12, 11)


def test_redaction_masks_meta_tokens() -> None:
    text = f"GET https://graph.facebook.com/v27.0/me?access_token={META_TOKEN}&x=1 {META_TOKEN}"
    out = redact_text(text)
    assert META_TOKEN not in out
    assert "access_token=" not in out.replace("[REDACTED]", "")


def test_httpx_request_logging_is_silenced(tmp_path: Path) -> None:
    configure_logging(None)
    assert logging.getLogger("httpx").getEffectiveLevel() >= logging.WARNING


# -- Graph client ----------------------------------------------------------------


def test_classify_error_codes() -> None:
    def err(code: int, sub: int | None = None, message: str = "x") -> dict[str, Any]:
        return {"error": {"code": code, "error_subcode": sub, "message": message}}

    assert classify(err(190), 400).code == "meta_token_invalid"
    assert classify(err(17, 2446079), 400).retryable
    assert classify(err(80004), 400).code == "meta_rate_limited"
    assert classify(err(4, 1504022), 400).retryable
    assert classify(err(100, 1487534), 400).code == "meta_request_too_large"
    assert classify(err(100, 3191001), 400).code == "meta_permission_denied"
    assert classify(err(200), 403).code == "meta_permission_denied"
    assert classify(err(100, message="appsecret_proof required"), 400).code == (
        "meta_appsecret_required"
    )
    assert classify(err(2), 500).retryable
    assert classify(None, 502).retryable
    assert classify(err(100, 33), 400).code == "meta_invalid_request:33"


class Recorder:
    def __init__(self, responses: list[httpx.Response]) -> None:
        self.responses = responses
        self.requests: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        return self.responses.pop(0)


def _client(rec: Recorder) -> tuple[MetaGraphClient, list[float]]:
    sleeps: list[float] = []
    http = httpx.Client(transport=httpx.MockTransport(rec))
    return MetaGraphClient(http, META_TOKEN, sleep=sleeps.append), sleeps


def test_paging_uses_cursor_not_next_url() -> None:
    rec = Recorder(
        [
            httpx.Response(
                200,
                json={
                    "data": [{"id": "act_1", "account_id": "1", "currency": "TRY"}],
                    "paging": {
                        "cursors": {"after": "CUR1"},
                        "next": "https://evil.example/next?access_token=leak",
                    },
                },
            ),
            httpx.Response(
                200,
                json={
                    "data": [
                        {"id": "act_2", "account_id": "2", "business": {"name": "WebYüz"}},
                        {"id": "bogus", "account_id": "x"},
                    ],
                    "paging": {"cursors": {"after": "CUR2"}},
                },
            ),
        ]
    )
    c, _ = _client(rec)
    rows = c.ad_accounts()
    assert [r.id for r in rows] == ["act_1", "act_2"]
    assert rows[1].business_name == "WebYüz"
    assert all(r.url.host == "graph.facebook.com" for r in rec.requests)
    assert rec.requests[0].url.path == f"/{API_VERSION}/me/adaccounts"
    assert rec.requests[1].url.params["after"] == "CUR1"
    assert rec.requests[0].url.params["access_token"] == META_TOKEN
    assert all(r.method == "GET" for r in rec.requests)


def test_rate_limit_backs_off_then_succeeds() -> None:
    limited = httpx.Response(400, json={"error": {"code": 17, "error_subcode": 2446079}})
    rec = Recorder([limited, limited, httpx.Response(200, json={"id": "9", "name": "SU"})])
    c, sleeps = _client(rec)
    assert c.me() == MetaIdentity(id="9", name="SU")
    assert sleeps == [2.0, 4.0]


def test_token_error_is_not_retried_and_leaks_nothing() -> None:
    rec = Recorder([httpx.Response(400, json={"error": {"code": 190, "message": META_TOKEN}})])
    c, sleeps = _client(rec)
    with pytest.raises(MetaApiError) as exc:
        c.me()
    assert exc.value.code == "meta_token_invalid"
    assert META_TOKEN not in str(exc.value)
    assert sleeps == []


def test_network_errors_give_up_after_attempts() -> None:
    def boom(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("down", request=request)

    sleeps: list[float] = []
    c = MetaGraphClient(
        httpx.Client(transport=httpx.MockTransport(boom)), META_TOKEN, sleep=sleeps.append
    )
    with pytest.raises(MetaApiError) as exc:
        c.me()
    assert exc.value.code == "meta_network_error"
    assert len(sleeps) == 3


def test_insights_params_and_parsing() -> None:
    rec = Recorder(
        [
            httpx.Response(
                200,
                json={
                    "data": [
                        {
                            "campaign_id": "11",
                            "impressions": "1000",
                            "clicks": "25",
                            "spend": "123.45",
                            "date_start": "2026-12-01",
                            "date_stop": "2026-12-01",
                        },
                        {"campaign_id": "11", "date_start": "bad"},
                    ]
                },
            )
        ]
    )
    c, _ = _client(rec)
    rows = c.daily_insights("act_1", "campaign", date(2026, 12, 1), date(2026, 12, 7))
    assert rows == [MetaInsightRow("11", date(2026, 12, 1), 1000, 25, "123.45")]
    params = rec.requests[0].url.params
    assert params["level"] == "campaign"
    assert params["time_increment"] == "1"
    assert json.loads(params["time_range"]) == {"since": "2026-12-01", "until": "2026-12-07"}
    with pytest.raises(ValueError, match="ad"):
        c.daily_insights("act_1", "ad", date(2026, 12, 1), date(2026, 12, 7))


# -- service through the API ---------------------------------------------------------


class FakeMeta:
    def __init__(self) -> None:
        self.tokens: list[str] = []
        self.accounts = [
            MetaAdAccountRow("act_100", "100", "Mağaza TR", "TRY", "Europe/Istanbul", 1, 0, "BM"),
            MetaAdAccountRow("act_200", "200", "Shop JP", "JPY", "Asia/Tokyo", 2, 3, None),
        ]
        self.fail: MetaApiError | None = None
        self.too_large_once = False
        self.insight_calls: list[tuple[str, date, date]] = []

    def __call__(self, token: str) -> FakeMeta:
        self.tokens.append(token)
        return self

    def me(self) -> MetaIdentity:
        if self.fail:
            raise self.fail
        return MetaIdentity("555", "WebYüz Sistem")

    def ad_accounts(self) -> list[MetaAdAccountRow]:
        return list(self.accounts)

    def campaigns(self, account_id: str) -> list[MetaCampaignRow]:
        if self.fail:
            raise self.fail
        return [
            MetaCampaignRow("11", "Kış İndirimi", "ACTIVE", "ACTIVE", "OUTCOME_SALES", 15000, None),
            MetaCampaignRow("12", "Marka", "PAUSED", "PAUSED", "OUTCOME_AWARENESS", None, 300000),
        ]

    def daily_insights(
        self, account_id: str, level: str, since: date, until: date
    ) -> list[MetaInsightRow]:
        self.insight_calls.append((level, since, until))
        if self.too_large_once and level == "campaign" and since < until:
            self.too_large_once = False
            raise MetaApiError("meta_request_too_large")
        rows: list[MetaInsightRow] = []
        day = since
        while day <= until:
            if level == "account":
                # Includes 1 TRY spend on an archived campaign absent from campaign rows.
                rows.append(MetaInsightRow(None, day, 300, 12, "51.00"))
            else:
                rows.append(MetaInsightRow("11", day, 200, 10, "40.00"))
                rows.append(MetaInsightRow("12", day, 100, 2, "10.00"))
            day += timedelta(days=1)
        return rows


@pytest.fixture
def meta() -> FakeMeta:
    return FakeMeta()


@pytest.fixture
def mclient(settings: Settings, store: InMemorySecretStore, meta: FakeMeta) -> Iterator[TestClient]:
    engine = bootstrap_database(settings)
    app = create_app(
        settings, token=TOKEN, port=0, engine=engine, secret_store=store, meta_gateway_factory=meta
    )
    with TestClient(app, headers={"Authorization": f"Bearer {TOKEN}"}) as c:
        yield c
    engine.dispose()


def _set_token(c: TestClient) -> None:
    r = c.put("/api/v1/credentials/meta_access_token", json={"value": META_TOKEN})
    assert r.status_code in (200, 204), r.text


def test_requires_token(mclient: TestClient, meta: FakeMeta) -> None:
    s = mclient.get(f"{BASE}/status").json()
    assert s["token_configured"] is False
    assert s["api_version"] == API_VERSION
    r = mclient.post(f"{BASE}/verify")
    assert r.status_code == 409
    assert r.json()["error"]["code"] == "meta_token_missing"
    assert meta.tokens == []
    bad = mclient.put("/api/v1/credentials/meta_access_token", json={"value": "short"})
    assert bad.status_code == 400


def test_verify_discover_sync_report(mclient: TestClient, meta: FakeMeta) -> None:
    _set_token(mclient)
    assert mclient.get(f"{BASE}/status").json()["token_configured"] is True
    me = mclient.post(f"{BASE}/verify").json()
    assert me == {"id": "555", "name": "WebYüz Sistem"}
    assert meta.tokens == [META_TOKEN]

    accounts = mclient.post(f"{BASE}/accounts/discover").json()
    assert {a["id"] for a in accounts} == {"act_100", "act_200"}
    tr = next(a for a in accounts if a["id"] == "act_100")
    assert tr["currency_code"] == "TRY"
    assert tr["business_name"] == "BM"
    assert tr["visible"] is True

    r = mclient.post(f"{BASE}/accounts/act_100/sync", json={"days": 7})
    assert r.status_code == 200, r.text
    synced = r.json()
    assert synced["last_sync_status"] == "ok"
    assert (
        date.fromisoformat(synced["synced_to"]) - date.fromisoformat(synced["synced_from"])
    ).days == 6

    rep = mclient.get(
        f"{BASE}/accounts/act_100/report",
        params={"date_from": synced["synced_from"], "date_to": synced["synced_to"]},
    ).json()
    assert rep["coverage_complete"] is True
    # Totals come from account-level rows (they include archived campaigns).
    assert rep["totals"]["impressions"] == 7 * 300
    assert rep["totals"]["spend_micros"] == 7 * 51_000_000
    assert rep["totals"]["cpc_micros"] == 51_000_000 // 12
    assert len(rep["days"]) == 7
    first, second = rep["campaigns"]
    assert first["campaign_id"] == "11"
    assert first["spend_micros"] == 7 * 40_000_000
    assert first["daily_budget_micros"] == 150_000_000
    assert second["lifetime_budget_micros"] == 3_000_000_000
    assert first["name"] == "Kış İndirimi"

    wider = mclient.get(
        f"{BASE}/accounts/act_100/report",
        params={"date_from": "2020-01-01", "date_to": synced["synced_to"]},
    )
    assert wider.status_code == 400  # over 400 days


def test_resync_replaces_window_and_coverage(mclient: TestClient, meta: FakeMeta) -> None:
    _set_token(mclient)
    mclient.post(f"{BASE}/accounts/discover")
    mclient.post(f"{BASE}/accounts/act_100/sync", json={"days": 7})
    second = mclient.post(f"{BASE}/accounts/act_100/sync", json={"days": 7}).json()
    rep = mclient.get(
        f"{BASE}/accounts/act_100/report",
        params={"date_from": second["synced_from"], "date_to": second["synced_to"]},
    ).json()
    assert rep["totals"]["impressions"] == 7 * 300  # not doubled
    before = date.fromisoformat(second["synced_from"]) - timedelta(days=3)
    partial = mclient.get(
        f"{BASE}/accounts/act_100/report",
        params={"date_from": before.isoformat(), "date_to": second["synced_to"]},
    ).json()
    assert partial["coverage_complete"] is False
    assert mclient.post(f"{BASE}/accounts/act_100/sync", json={"days": 14}).status_code == 422


def test_too_large_request_is_split(mclient: TestClient, meta: FakeMeta) -> None:
    _set_token(mclient)
    mclient.post(f"{BASE}/accounts/discover")
    meta.too_large_once = True
    r = mclient.post(f"{BASE}/accounts/act_100/sync", json={"days": 30})
    assert r.status_code == 200, r.text
    campaign_calls = [c for c in meta.insight_calls if c[0] == "campaign"]
    assert len(campaign_calls) == 3  # failed full range, then two halves
    rep = mclient.get(
        f"{BASE}/accounts/act_100/report",
        params={"date_from": r.json()["synced_from"], "date_to": r.json()["synced_to"]},
    ).json()
    assert rep["campaigns"][0]["impressions"] == 30 * 200


def test_sync_failure_is_recorded(mclient: TestClient, meta: FakeMeta) -> None:
    _set_token(mclient)
    mclient.post(f"{BASE}/accounts/discover")
    meta.fail = MetaApiError("meta_permission_denied")
    r = mclient.post(f"{BASE}/accounts/act_100/sync", json={"days": 7})
    assert r.status_code == 502
    assert r.json()["error"]["code"] == "meta_permission_denied"
    acc = next(a for a in mclient.get(f"{BASE}/accounts").json() if a["id"] == "act_100")
    assert acc["last_sync_status"] == "failed"
    assert acc["last_sync_error"] == "meta_permission_denied"
    assert acc["synced_from"] is None


def test_discovery_hides_missing_accounts_and_assigns_client(
    mclient: TestClient, meta: FakeMeta
) -> None:
    _set_token(mclient)
    mclient.post(f"{BASE}/accounts/discover")
    meta.accounts = meta.accounts[:1]
    accounts = mclient.post(f"{BASE}/accounts/discover").json()
    jp = next(a for a in accounts if a["id"] == "act_200")
    assert jp["visible"] is False
    r = mclient.post(f"{BASE}/accounts/act_200/sync", json={"days": 7})
    assert r.json()["error"]["code"] == "meta_account_not_visible"
    assert mclient.get(f"{BASE}/status").json()["visible_accounts"] == 1

    client_id = mclient.post("/api/v1/clients", json={"name": "Mağaza"}).json()["id"]
    r = mclient.patch(f"{BASE}/accounts/act_100", json={"client_id": client_id})
    assert r.json()["client_id"] == client_id
    missing = mclient.patch(f"{BASE}/accounts/act_100", json={"client_id": "nope"})
    assert missing.status_code == 404
    cleared = mclient.patch(f"{BASE}/accounts/act_100", json={"client_id": None})
    assert cleared.json()["client_id"] is None
    assert (
        mclient.get(
            f"{BASE}/accounts/act_999/report?date_from=2026-12-01&date_to=2026-12-02"
        ).status_code
        == 404
    )


def test_meta_module_never_writes() -> None:
    """Static guard: the Meta integration issues GET requests only."""
    src = Path(__file__).parents[1] / "src" / "webyuz_backend" / "integrations" / "meta_ads"
    text = "\n".join(p.read_text(encoding="utf-8") for p in src.glob("*.py"))
    for verb in (".post(", ".put(", ".patch(", ".delete(", '"POST"', '"DELETE"'):
        assert verb not in text


# -- signals (ADR-031) ---------------------------------------------------------------

from webyuz_backend.services.meta_signals import CampaignFacts, meta_signals  # noqa: E402


def _facts(cid: str, **kw: Any) -> CampaignFacts:
    base: dict[str, Any] = {
        "objective": "OUTCOME_TRAFFIC",
        "effective_status": "ACTIVE",
        "impressions": 10_000,
        "clicks": 200,
        "spend_micros": 100_000_000,
        "days": {},
    }
    base.update(kw)
    return CampaignFacts(campaign_id=cid, **base)


def _signals(campaigns: list[CampaignFacts], status: int | None = 1, **kw: Any) -> list[str]:
    imp = sum(c.impressions for c in campaigns)
    clk = sum(c.clicks for c in campaigns)
    spend = sum(c.spend_micros for c in campaigns)
    args: dict[str, Any] = {
        "account_status": status,
        "impressions": imp,
        "clicks": clk,
        "spend_micros": spend,
        "campaigns": campaigns,
        "date_from": date(2026, 12, 1),
        "date_to": date(2026, 12, 10),
        "coverage_complete": True,
    }
    args.update(kw)
    return [f"{s.code}:{s.campaign_id or ''}:{s.severity}" for s in meta_signals(**args)]


def test_signal_account_status() -> None:
    assert _signals([], status=2) == ["MA-001::high"]
    assert _signals([], status=9) == ["MA-001::medium"]
    assert _signals([], status=1) == []
    assert _signals([], status=None) == []


def test_signal_spend_without_clicks_only_for_click_objectives() -> None:
    quiet = _facts("1", clicks=0, impressions=2000)
    awareness = _facts("2", clicks=0, impressions=2000, objective="OUTCOME_AWARENESS")
    out = _signals([quiet, awareness, _facts("3"), _facts("4")])
    assert "MA-002:1:medium" in out
    assert not any(s.startswith("MA-002:2") for s in out)


def test_signal_low_ctr_and_high_cpc() -> None:
    normal = [
        _facts(str(i), impressions=10_000, clicks=200, spend_micros=100_000_000) for i in range(3)
    ]
    low = _facts("low", impressions=10_000, clicks=20, spend_micros=10_000_000)
    costly = _facts("cpc", impressions=10_000, clicks=60, spend_micros=300_000_000)
    out = _signals([*normal, low, costly])
    assert "MA-003:low:medium" in out
    assert "MA-004:cpc:medium" in out
    assert not any(s.startswith(("MA-003:0", "MA-004:0")) for s in out)


def test_signal_delivery_stopped() -> None:
    days = {date(2026, 12, d): (500 if d <= 6 else 0) for d in range(1, 11)}
    stopped = _facts("s", impressions=3000, days=days)
    running = _facts("r", impressions=3000, days={date(2026, 12, 10): 100, date(2026, 12, 1): 2900})
    paused = _facts("p", impressions=3000, days=days, effective_status="PAUSED")
    out = _signals([stopped, running, paused])
    assert "MA-005:s:medium" in out
    assert not any(s.startswith(("MA-005:r", "MA-005:p")) for s in out)
    # Not judged on a partial or short period.
    assert not any(s.startswith("MA-005") for s in _signals([stopped], coverage_complete=False))
    assert not any(s.startswith("MA-005") for s in _signals([stopped], date_from=date(2026, 12, 6)))


def test_signal_concentration_and_order() -> None:
    big = _facts("big", spend_micros=900_000_000)
    small = [_facts(str(i), spend_micros=40_000_000) for i in range(2)]
    out = _signals([big, *small], status=3)
    assert out[0] == "MA-001::high"
    assert "MA-006:big:info" in out
    assert out[-1].endswith(":info")


def test_report_includes_signals(mclient: TestClient, meta: FakeMeta) -> None:
    meta.accounts[0] = MetaAdAccountRow(
        "act_100", "100", "Mağaza TR", "TRY", "Europe/Istanbul", 9, 0, None
    )
    _set_token(mclient)
    mclient.post(f"{BASE}/accounts/discover")
    synced = mclient.post(f"{BASE}/accounts/act_100/sync", json={"days": 7}).json()
    rep = mclient.get(
        f"{BASE}/accounts/act_100/report",
        params={"date_from": synced["synced_from"], "date_to": synced["synced_to"]},
    ).json()
    assert rep["signals"][0] == {
        "code": "MA-001",
        "severity": "medium",
        "campaign_id": None,
        "values": {"status": 9},
    }


# -- automatic sync (ADR-031) --------------------------------------------------------


def _auto(mclient: TestClient) -> Any:
    return mclient.app.state.webyuz.meta_auto_sync  # type: ignore[attr-defined]


def test_auto_sync_follows_settings_and_interval(mclient: TestClient, meta: FakeMeta) -> None:
    auto = _auto(mclient)
    assert auto.tick() == []  # no token, auto sync off
    _set_token(mclient)
    mclient.post(f"{BASE}/accounts/discover")
    assert auto.tick() == []  # auto sync off by default
    assert mclient.patch("/api/v1/settings", json={"auto_sync_enabled": True}).status_code == 200
    first = auto.tick()
    assert sorted(first) == ["act_100", "act_200"]
    accounts = {a["id"]: a for a in mclient.get(f"{BASE}/accounts").json()}
    assert accounts["act_100"]["last_sync_status"] == "ok"
    days = date.fromisoformat(accounts["act_100"]["synced_to"]) - date.fromisoformat(
        accounts["act_100"]["synced_from"]
    )
    assert days.days == 29
    assert auto.tick() == []  # not due again within the interval
    later = datetime.now(UTC) + timedelta(hours=25)
    assert sorted(auto.tick(later)) == ["act_100", "act_200"]


def test_auto_sync_stops_on_token_error(mclient: TestClient, meta: FakeMeta) -> None:
    _set_token(mclient)
    mclient.post(f"{BASE}/accounts/discover")
    mclient.patch("/api/v1/settings", json={"auto_sync_enabled": True})
    meta.fail = MetaApiError("meta_token_invalid")
    attempted = _auto(mclient).tick()
    assert len(attempted) == 1  # stopped after the first account
    failed = [
        a for a in mclient.get(f"{BASE}/accounts").json() if a["last_sync_status"] == "failed"
    ]
    assert [a["last_sync_error"] for a in failed] == ["meta_token_invalid"]
