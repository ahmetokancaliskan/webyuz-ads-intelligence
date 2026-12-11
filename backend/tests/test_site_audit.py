"""Phase 6: web site audit (ADR-023). No real network: a fake site, and the
connection guard is tested with a fake resolver (blocked before any connect)."""

from __future__ import annotations

from typing import Any

import httpcore
import httpx
import pytest

from tests.google_harness import Harness
from tests.test_audit import synced
from tests.test_sync import sync_tree
from webyuz_backend.webaudit.html_facts import extract
from webyuz_backend.webaudit.rules import Page, SiteContext, evaluate
from webyuz_backend.webaudit.safe_http import (
    MAX_BYTES,
    BlockedURLError,
    FetchResult,
    GuardedBackend,
    check_url,
    fetch,
    make_client,
)

HOME = """<!doctype html><html lang="tr"><head>
<title>Gülüş Diş Kliniği</title>
<meta name="description" content="İmplant ve estetik diş tedavisi">
<meta name="viewport" content="width=device-width, initial-scale=1">
<script async src="https://www.googletagmanager.com/gtag/js?id=AW-123456789"></script>
<script>gtag('config', 'G-ABC123XYZ');
gtag('event', 'conversion', {send_to: 'AW-123456789/x'});</script>
</head><body><h1>Gülüş</h1>
<a href="tel:+902120000000">Ara</a> <a href="https://wa.me/905000000000">WhatsApp</a>
<a href="/implant">İmplant</a> <a href="/iletisim#form">İletişim</a> <a href="/broken">Eski</a>
<a href="/brosur.pdf">PDF</a> <a href="/gizli/sayfa">Gizli</a> <a href="https://baska.example/x">Dış</a>
<img src="http://cdn.example.com/a.jpg"><img src="/b.jpg" alt="b"><form action="/f"></form>
</body></html>"""

LANDING_BARE = """<html><head><title>Kampanya</title></head><body><h1>İndirim</h1>
<p>Bilgi için mağazamıza gelin.</p></body></html>"""


def page(html: str, status: int = 200, **headers: str) -> httpx.Response:
    return httpx.Response(status, html=html, headers=headers)


@pytest.mark.parametrize(
    ("url", "code"),
    [
        ("file:///etc/passwd", "scheme_not_allowed"),
        ("ftp://example.com/", "scheme_not_allowed"),
        ("http://127.0.0.1/", "address_not_allowed"),
        ("http://[::1]/", "address_not_allowed"),
        ("http://[::ffff:127.0.0.1]/", "address_not_allowed"),
        ("http://10.0.0.5/", "address_not_allowed"),
        ("http://169.254.169.254/latest/meta-data/", "address_not_allowed"),
        ("http://100.64.0.1/", "address_not_allowed"),
        ("http://localhost/", "host_not_allowed"),
        ("http://intranet/", "host_not_allowed"),
        ("http://nas.local/", "host_not_allowed"),
        ("https://user:pw@example.com/", "credentials_in_url"),
        ("https://example.com:8443/", "port_not_allowed"),
        ("http://example.com:22/", "port_not_allowed"),
    ],
)
def test_unsafe_urls_are_refused(url: str, code: str) -> None:
    with pytest.raises(BlockedURLError) as exc:
        check_url(url)
    assert exc.value.code == code


def test_public_urls_are_allowed() -> None:
    for url in (
        "https://example.com/",
        "http://www.example.com.tr/x?y=1",
        "https://93.184.216.34/",
    ):
        assert check_url(url) == url


@pytest.mark.parametrize(
    "answer",
    [["10.0.0.1"], ["93.184.216.34", "127.0.0.1"], ["fe80::1"], ["::ffff:192.168.1.1"]],
)
def test_guard_refuses_any_internal_address_before_connecting(answer: list[str]) -> None:
    backend = GuardedBackend(lambda _h, _p: answer)
    with pytest.raises(httpcore.ConnectError, match="blocked:address_not_allowed"):
        backend.connect_tcp("rebind.example.com", 443)


def test_guard_connects_to_the_checked_address(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[tuple[str, int]] = []

    def fake_connect(self: Any, host: str, port: int, *a: Any, **k: Any) -> str:
        seen.append((host, port))
        return "stream"

    monkeypatch.setattr(httpcore.SyncBackend, "connect_tcp", fake_connect)
    backend = GuardedBackend(lambda _h, _p: ["93.184.216.34"])
    assert backend.connect_tcp("example.com", 443) == "stream"  # type: ignore[comparison-overlap]
    assert seen == [("93.184.216.34", 443)]  # no second DNS lookup by the socket layer
    with pytest.raises(httpcore.ConnectError):
        backend.connect_tcp("example.com", 8080)


def test_real_client_blocks_rebinding_end_to_end() -> None:
    """The production client, with DNS answering a private address: no connection."""
    with make_client(lambda _h, _p: ["192.168.1.10"]) as client:
        r = fetch(client, "https://rebind.example.com/")
    assert r.error_code == "blocked:address_not_allowed"
    assert r.status_code is None


def _mock(handler: Any) -> httpx.Client:
    return httpx.Client(transport=httpx.MockTransport(handler), follow_redirects=False)


def test_redirects_are_followed_checked_and_capped() -> None:
    def handler(req: httpx.Request) -> httpx.Response:
        path = req.url.path
        if path == "/a":
            return httpx.Response(301, headers={"location": "/b"})
        if path == "/b":
            return httpx.Response(302, headers={"location": "https://example.com/c"})
        if path == "/evil":
            return httpx.Response(302, headers={"location": "http://169.254.169.254/"})
        if path.startswith("/loop"):
            n = int(path[5:] or 0)
            return httpx.Response(302, headers={"location": f"/loop{n + 1}"})
        return page("<html><title>ok</title></html>")

    with _mock(handler) as c:
        r = fetch(c, "http://example.com/a")
        assert (r.status_code, r.final_url) == (200, "https://example.com/c")
        assert r.redirects == ["http://example.com/b", "https://example.com/c"]
        assert fetch(c, "https://example.com/evil").error_code == "blocked:address_not_allowed"
        assert fetch(c, "https://example.com/loop").error_code == "too_many_redirects"


def test_large_bodies_are_cut() -> None:
    big = "<html>" + "x" * (MAX_BYTES + 10)
    with _mock(lambda _r: page(big)) as c:
        r = fetch(c, "https://example.com/")
    assert r.truncated
    assert r.bytes == MAX_BYTES


def test_static_html_facts() -> None:
    f = extract(HOME, "https://www.gulus.example/")
    assert f.title == "Gülüş Diş Kliniği"
    assert f.lang == "tr"
    assert f.ads_ids == ["AW-123456789"]
    assert f.ga4_ids == ["G-ABC123XYZ"]
    assert f.conversion_event
    assert f.tel_links == ["+902120000000"]
    assert f.whatsapp_links == 1
    assert f.forms == 1
    assert f.insecure_resources == 1
    assert f.images_without_alt == 1
    assert "https://www.gulus.example/implant" in f.internal_links
    assert "https://www.gulus.example/iletisim" in f.internal_links  # fragment dropped
    assert all("baska.example" not in u for u in f.internal_links)


def _p(source: str, html: str | None, status: int = 200, *, home: bool = False, **kw: Any) -> Page:
    url = kw.pop("url", "https://gulus.example/")
    r = FetchResult(url=url, final_url=kw.pop("final_url", url), status_code=status, **kw)
    return Page(source, r, extract(html, r.final_url) if html else None, is_home=home)  # type: ignore[arg-type]


def test_rules_on_a_bare_ad_landing_page() -> None:
    pages = [
        _p("site", HOME, home=True),
        _p("ad", LANDING_BARE, url="https://kampanya.example/x"),
        _p("ad", None, 404, url="https://gulus.example/eski"),
        _p("site", None, None, url="https://gulus.example/broken", error_code="timeout"),  # type: ignore[arg-type]
    ]
    ctx = SiteContext("gulus.example", gtm_container_id="GTM-ABCD12", phone_first=True)
    rules = {(f.rule_id, f.url): f for f in evaluate(pages, ctx)}
    bare = "https://kampanya.example/x"
    assert rules[("WEB-001", "https://gulus.example/eski")].severity == "critical"
    assert rules[("WEB-001", "https://gulus.example/broken")].severity == "medium"
    for rule in ("WEB-004", "WEB-005", "WEB-007", "WEB-008", "WEB-014"):
        assert (rule, bare) in rules, rule
    assert ("WEB-012", "https://gulus.example/") in rules
    assert ("WEB-005", "https://gulus.example/") not in rules  # tags seen on the home page
    assert ("WEB-006", "https://gulus.example/") not in rules  # page has no GTM at all
    findings = evaluate(pages, ctx)
    order = ["critical", "high", "medium", "low", "info"]
    assert [order.index(f.severity) for f in findings] == sorted(
        order.index(f.severity) for f in findings
    )


def test_web_conversions_without_any_google_tag_is_critical() -> None:
    pages = [_p("site", LANDING_BARE, home=True)]
    ctx = SiteContext("gulus.example", has_webpage_conversions=True)
    assert any(f.rule_id == "WEB-015" and f.severity == "critical" for f in evaluate(pages, ctx))
    with_tag = [_p("site", HOME, home=True)]
    assert all(f.rule_id != "WEB-015" for f in evaluate(with_tag, ctx))


def test_noindex_and_wrong_gtm_container() -> None:
    html = HOME.replace("<head>", '<head><meta name="robots" content="noindex"><!-- GTM-ZZZZ99 -->')
    pages = [_p("site", html, home=True)]
    ids = {
        f.rule_id
        for f in evaluate(pages, SiteContext("gulus.example", gtm_container_id="GTM-ABCD12"))
    }
    assert {"WEB-009", "WEB-006"} <= ids


# ---- end to end through the API ---------------------------------------------


def fake_site(requests: list[str]) -> Any:
    def handler(req: httpx.Request) -> httpx.Response:
        url = str(req.url)
        requests.append(url)
        assert req.method == "GET"
        assert "Cookie" not in req.headers
        if req.url.host == "example.com":  # the ads' final URL host
            return page(LANDING_BARE)
        path = req.url.path
        if path == "/robots.txt":
            return httpx.Response(200, text="User-agent: *\nDisallow: /gizli/\n")
        if path == "/":
            return page(HOME)
        if path == "/broken":
            return page("<html>yok</html>", 404)
        return page(HOME.replace("Gülüş Diş Kliniği", path))

    return handler


def test_site_audit_runs_through_the_api(h: Harness) -> None:
    acc = synced(h, {"ads": sync_tree()["ads"]})
    requests: list[str] = []
    h.site = fake_site(requests)
    c = h.client.post(
        "/api/v1/clients",
        json={
            "name": "Gülüş",
            "website": "https://www.gulus.example",
            "sector_code": "dental_clinic",
            "profile": {"ads_account_id": acc},
        },
    ).json()
    r = h.client.post("/api/v1/site-audits", json={"client_id": c["id"]})
    assert r.status_code == 202, r.text
    audit = h.client.get(f"/api/v1/site-audits/{r.json()['id']}").json()
    assert audit["status"] == "succeeded"
    urls = [p["url"] for p in audit["pages"]]
    assert urls[0] == "https://www.gulus.example"
    assert audit["pages"][0]["is_home"] is True
    assert not any("gizli" in u for u in requests)  # robots.txt respected
    assert not any(u.endswith(".pdf") for u in requests)
    assert not any("baska.example" in u for u in requests)  # other sites are not crawled
    assert "https://example.com/implant" in urls  # ad final URL
    assert len(requests) == len(set(requests))  # every URL fetched once
    assert audit["requests"] == len(requests)
    rules = {(f["rule_id"], f["url"]) for f in audit["findings"]}
    assert ("WEB-001", "https://www.gulus.example/broken") in rules
    assert ("WEB-008", "https://example.com/implant") in rules
    assert ("WEB-014", "https://example.com/implant") in rules
    latest = h.client.get("/api/v1/site-audits/latest", params={"client_id": c["id"]}).json()
    assert latest["id"] == audit["id"]


def test_site_audit_needs_a_website_or_account(h: Harness) -> None:
    c = h.client.post("/api/v1/clients", json={"name": "Boş"}).json()
    r = h.client.post("/api/v1/site-audits", json={"client_id": c["id"]})
    assert r.json()["error"]["code"] == "no_website"
    assert h.client.get("/api/v1/site-audits/latest", params={"client_id": c["id"]}).json() is None


# ---- PageSpeed Insights ---------------------------------------------------------

PSI_KEY = "AIza" + "B" * 35


def psi_body(perf: float, lcp_cat: str = "SLOW", *, field: bool = True) -> dict[str, Any]:
    body: dict[str, Any] = {
        "analysisUTCTimestamp": "2026-12-11T09:00:00.000Z",
        "lighthouseResult": {
            "finalUrl": "https://www.gulus.example/",
            "lighthouseVersion": "13.0.0",
            "categories": {
                "performance": {"score": perf},
                "seo": {"score": 0.92},
                "accessibility": {"score": 0.81},
                "best-practices": {"score": 1},
            },
            "audits": {
                "largest-contentful-paint": {"numericValue": 5123.4},
                "cumulative-layout-shift": {"numericValue": 0.02},
            },
        },
    }
    if field:
        body["loadingExperience"] = {
            "overall_category": "SLOW",
            "metrics": {
                "LARGEST_CONTENTFUL_PAINT_MS": {"percentile": 4800, "category": lcp_cat},
                "CUMULATIVE_LAYOUT_SHIFT_SCORE": {"percentile": 3, "category": "FAST"},
            },
        }
    return body


def test_pagespeed_summary_keeps_scores_lab_and_field_data() -> None:
    from webyuz_backend.integrations.pagespeed import summarize

    s = summarize(psi_body(0.42), "MOBILE")
    assert s["scores"] == {"performance": 42, "seo": 92, "accessibility": 81, "best_practices": 100}
    assert s["lab"]["lcp_ms"] == 5123.4
    assert s["lab"]["tbt_ms"] is None  # missing stays missing, never zero
    assert s["field"]["metrics"]["LARGEST_CONTENTFUL_PAINT_MS"] == {
        "p75": 4800.0,
        "category": "SLOW",
    }
    assert summarize(psi_body(0.9, field=False), "MOBILE")["field"] is None


def test_site_audit_with_pagespeed_sends_key_in_header_only(h: Harness) -> None:
    requests: list[str] = []
    psi_calls: list[httpx.Request] = []
    site = fake_site(requests)

    def handler(req: httpx.Request) -> httpx.Response:
        if req.url.host == "www.googleapis.com":
            psi_calls.append(req)
            return httpx.Response(200, json=psi_body(0.31))
        return site(req)

    h.site = handler
    assert (
        h.client.put("/api/v1/credentials/pagespeed_api_key", json={"value": PSI_KEY}).status_code
        == 204
    )
    c = h.client.post(
        "/api/v1/clients", json={"name": "G", "website": "https://www.gulus.example"}
    ).json()
    r = h.client.post("/api/v1/site-audits", json={"client_id": c["id"], "pagespeed": True})
    audit = h.client.get(f"/api/v1/site-audits/{r.json()['id']}").json()
    assert [(q.url.params["strategy"], q.url.params.get_list("category")) for q in psi_calls] == [
        ("MOBILE", ["PERFORMANCE", "SEO", "ACCESSIBILITY", "BEST_PRACTICES"]),
        ("DESKTOP", ["PERFORMANCE", "SEO", "ACCESSIBILITY", "BEST_PRACTICES"]),
    ]
    for q in psi_calls:
        assert q.headers["X-goog-api-key"] == PSI_KEY
        assert PSI_KEY not in str(q.url)
    ps = audit["pagespeed"]
    assert ps["with_key"] is True
    assert ps["pages"][0]["mobile"]["scores"]["performance"] == 31
    ids = {f["rule_id"] for f in audit["findings"]}
    assert {"WEB-016", "WEB-017"} <= ids
    assert PSI_KEY not in r.text + str(audit)


def test_pagespeed_quota_error_is_recorded_not_fatal(h: Harness) -> None:
    site = fake_site([])

    def handler(req: httpx.Request) -> httpx.Response:
        if req.url.host == "www.googleapis.com":
            return httpx.Response(429, json={"error": {"status": "RESOURCE_EXHAUSTED"}})
        return site(req)

    h.site = handler
    c = h.client.post(
        "/api/v1/clients", json={"name": "G", "website": "https://www.gulus.example"}
    ).json()
    r = h.client.post("/api/v1/site-audits", json={"client_id": c["id"], "pagespeed": True})
    audit = h.client.get(f"/api/v1/site-audits/{r.json()['id']}").json()
    assert audit["status"] == "succeeded"
    assert audit["pagespeed"]["error"] == "psi_quota_exceeded"
    assert audit["pagespeed"]["with_key"] is False
    assert "mobile" not in audit["pagespeed"]["pages"][0]
