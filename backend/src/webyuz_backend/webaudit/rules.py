"""Web site audit rules (WEB-001…WEB-017). Pure functions over fetched pages.

Pages come from two sources: ``site`` (the client's web site: home page plus a
few internal pages) and ``ad`` (unique final URLs of the linked Ads account's
ads). Findings are about what the static HTML shows; JavaScript is not run.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal
from urllib.parse import urlsplit

from webyuz_backend.webaudit.html_facts import PageFacts
from webyuz_backend.webaudit.safe_http import FetchResult

Severity = Literal["critical", "high", "medium", "low", "info"]
SLOW_MS = 3000
LARGE_BYTES = 1024 * 1024
WEBPAGE_CONVERSION_TYPES = frozenset({"WEBPAGE", "WEBPAGE_CODELESS", "GOOGLE_ANALYTICS_4_CUSTOM"})

RULE_IDS = tuple(f"WEB-{i:03d}" for i in range(1, 18))
LOW_PERFORMANCE = 50


@dataclass
class Page:
    source: Literal["site", "ad"]
    fetch: FetchResult
    facts: PageFacts | None
    is_home: bool = False


@dataclass
class SiteContext:
    website_host: str | None
    gtm_container_id: str | None = None
    phone_first: bool = False
    has_webpage_conversions: bool = False


@dataclass
class SiteFinding:
    rule_id: str
    severity: Severity
    url: str
    evidence: dict[str, Any] = field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        return {
            "rule_id": self.rule_id,
            "severity": self.severity,
            "url": self.url,
            "evidence": self.evidence,
        }


def _host(url: str) -> str:
    h = (urlsplit(url).hostname or "").lower()
    return h[4:] if h.startswith("www.") else h


def _ok(p: Page) -> bool:
    return (
        p.fetch.error_code is None and p.fetch.status_code is not None and p.fetch.status_code < 400
    )


def _key(p: Page) -> bool:
    """Pages a visitor from an ad or search lands on: home page and ad final URLs."""
    return p.is_home or p.source == "ad"


def evaluate(pages: list[Page], ctx: SiteContext) -> list[SiteFinding]:
    out: list[SiteFinding] = []
    add = out.append
    for p in pages:
        f, r = p.facts, p.fetch
        if not _ok(p):
            sev: Severity = "critical" if p.source == "ad" else "high" if p.is_home else "medium"
            add(
                SiteFinding(
                    "WEB-001",
                    sev,
                    r.url,
                    {"status": r.status_code, "error": r.error_code, "source": p.source},
                )
            )
            continue
        if urlsplit(r.final_url).scheme != "https":
            add(SiteFinding("WEB-002", "high", r.url, {"final_url": r.final_url}))
        if len(r.redirects) >= 3 or (
            p.source == "ad" and r.redirects and _host(r.final_url) != _host(r.url)
        ):
            add(
                SiteFinding(
                    "WEB-003",
                    "medium",
                    r.url,
                    {"redirects": len(r.redirects), "final_url": r.final_url},
                )
            )
        if r.elapsed_ms > SLOW_MS and _key(p):
            add(SiteFinding("WEB-010", "medium", r.url, {"elapsed_ms": r.elapsed_ms}))
        if r.truncated or r.bytes > LARGE_BYTES:
            add(SiteFinding("WEB-013", "low", r.url, {"bytes": r.bytes}))
        if f is None:
            continue
        if _key(p) and not (
            f.viewport and "width=device-width" in f.viewport.replace(" ", "").lower()
        ):
            add(SiteFinding("WEB-004", "high", r.url, {"viewport": f.viewport}))
        if _key(p) and not (f.gtm_ids or f.ga4_ids or f.ads_ids):
            add(SiteFinding("WEB-005", "high", r.url, {}))
        if ctx.gtm_container_id and f.gtm_ids and ctx.gtm_container_id.upper() not in f.gtm_ids:
            add(
                SiteFinding(
                    "WEB-006",
                    "medium",
                    r.url,
                    {"expected": ctx.gtm_container_id, "found": ", ".join(f.gtm_ids)},
                )
            )
        if ctx.phone_first and _key(p) and not f.tel_links:
            add(SiteFinding("WEB-007", "medium", r.url, {}))
        if p.source == "ad" and not (f.forms or f.tel_links or f.whatsapp_links or f.mailto_links):
            add(SiteFinding("WEB-008", "high", r.url, {}))
        robots = (f.robots or "") + " " + r.headers.get("x-robots-tag", "").lower()
        if p.is_home and "noindex" in robots:
            add(SiteFinding("WEB-009", "high", r.url, {"robots": robots.strip()}))
        if p.source == "site" and (not f.title or not f.meta_description):
            add(
                SiteFinding(
                    "WEB-011",
                    "low",
                    r.url,
                    {"title": bool(f.title), "description": bool(f.meta_description)},
                )
            )
        if f.insecure_resources:
            add(SiteFinding("WEB-012", "medium", r.url, {"count": f.insecure_resources}))
        if p.source == "ad" and ctx.website_host and _host(r.final_url) != ctx.website_host:
            add(
                SiteFinding(
                    "WEB-014",
                    "info",
                    r.url,
                    {"host": _host(r.final_url), "website": ctx.website_host},
                )
            )
    # Account level: web conversions are counted, but no Google tag shows anywhere.
    fetched = [p for p in pages if _ok(p) and p.facts is not None]
    if (
        ctx.has_webpage_conversions
        and fetched
        and not any(
            p.facts and (p.facts.ads_ids or p.facts.gtm_ids or p.facts.conversion_event)
            for p in fetched
        )
    ):
        add(SiteFinding("WEB-015", "critical", fetched[0].fetch.url, {"pages": len(fetched)}))
    order = ["critical", "high", "medium", "low", "info"]
    out.sort(key=lambda x: (order.index(x.severity), x.rule_id, x.url))
    return out


def evaluate_pagespeed(results: list[dict[str, Any]]) -> list[SiteFinding]:
    """WEB-016 (lab: low mobile performance score) and WEB-017 (field: real Chrome
    users had a slow experience). Results without data produce no finding."""
    out: list[SiteFinding] = []
    for r in results:
        url, mobile = r.get("url", ""), r.get("mobile") or {}
        perf = (mobile.get("scores") or {}).get("performance")
        if isinstance(perf, int) and perf < LOW_PERFORMANCE:
            out.append(SiteFinding("WEB-016", "high", url, {"score": perf}))
        field_data = mobile.get("field") or {}
        slow = sorted(
            k for k, v in (field_data.get("metrics") or {}).items() if v.get("category") == "SLOW"
        )
        if slow or field_data.get("overall") == "SLOW":
            out.append(
                SiteFinding(
                    "WEB-017",
                    "high",
                    url,
                    {
                        "metrics": ", ".join(slow),
                        "origin_fallback": bool(field_data.get("origin_fallback")),
                    },
                )
            )
    return out
