"""PageSpeed Insights API v5 (Phase 6, ADR-023).

``GET https://www.googleapis.com/pagespeedonline/v5/runPagespeed`` with ``url``,
``strategy`` (MOBILE/DESKTOP), ``category`` (repeatable: PERFORMANCE, SEO,
ACCESSIBILITY, BEST_PRACTICES) and ``locale``. A key is optional ("recommended
for frequent, automated queries"); when the user stores one it is sent in the
``X-goog-api-key`` header, never in the URL. Only the public page URL is sent.

Field data (``loadingExperience``) exists only for pages with enough Chrome
traffic; it is absent otherwise and shown as "no field data", never as zero.
"""

from __future__ import annotations

import contextlib
from typing import Any

import httpx

ENDPOINT = "https://www.googleapis.com/pagespeedonline/v5/runPagespeed"
CATEGORIES = ("PERFORMANCE", "SEO", "ACCESSIBILITY", "BEST_PRACTICES")
_SCORE_KEYS = {
    "performance": "performance",
    "seo": "seo",
    "accessibility": "accessibility",
    "best-practices": "best_practices",
}
FIELD_METRICS = (
    "LARGEST_CONTENTFUL_PAINT_MS",
    "INTERACTION_TO_NEXT_PAINT",
    "CUMULATIVE_LAYOUT_SHIFT_SCORE",
    "FIRST_CONTENTFUL_PAINT_MS",
    "EXPERIMENTAL_TIME_TO_FIRST_BYTE",
)
LAB_AUDITS = {
    "largest-contentful-paint": "lcp_ms",
    "total-blocking-time": "tbt_ms",
    "cumulative-layout-shift": "cls",
    "first-contentful-paint": "fcp_ms",
    "speed-index": "speed_index_ms",
}
TIMEOUT = httpx.Timeout(90.0, connect=10.0)


class PageSpeedError(Exception):
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


def run(
    client: httpx.Client, url: str, strategy: str, key: str | None, locale: str = "tr"
) -> dict[str, Any]:
    params = httpx.QueryParams(
        {"url": url, "strategy": strategy, "locale": locale, "category": list(CATEGORIES)}
    )
    headers = {"X-goog-api-key": key} if key else {}
    try:
        resp = client.get(ENDPOINT, params=params, headers=headers, timeout=TIMEOUT)
    except httpx.TimeoutException:
        raise PageSpeedError("psi_timeout") from None
    except httpx.HTTPError:
        raise PageSpeedError("psi_network_error") from None
    if resp.status_code == 429:
        raise PageSpeedError("psi_quota_exceeded")
    if resp.status_code in (400, 403):
        reason = ""
        with contextlib.suppress(ValueError, KeyError, TypeError):
            reason = str(resp.json()["error"]["status"])
        raise PageSpeedError(f"psi_rejected:{reason or resp.status_code}"[:80])
    if resp.status_code >= 400:
        raise PageSpeedError(f"psi_http_{resp.status_code}")
    try:
        body = resp.json()
    except ValueError:
        raise PageSpeedError("psi_bad_response") from None
    return summarize(body, strategy)


def _num(v: Any) -> float | None:
    return float(v) if isinstance(v, int | float) and not isinstance(v, bool) else None


def summarize(body: dict[str, Any], strategy: str) -> dict[str, Any]:
    lh = body.get("lighthouseResult") or {}
    cats = lh.get("categories") or {}
    scores: dict[str, int | None] = {}
    for k, name in _SCORE_KEYS.items():
        score = _num((cats.get(k) or {}).get("score"))
        scores[name] = round(score * 100) if score is not None else None
    audits = lh.get("audits") or {}
    lab = {name: _num((audits.get(a) or {}).get("numericValue")) for a, name in LAB_AUDITS.items()}
    le = body.get("loadingExperience") or {}
    metrics: dict[str, dict[str, Any]] = {}
    for m in FIELD_METRICS:
        v = (le.get("metrics") or {}).get(m)
        if isinstance(v, dict) and _num(v.get("percentile")) is not None:
            metrics[m] = {
                "p75": _num(v.get("percentile")),
                "category": str(v.get("category") or "")[:20],
            }
    field_data = (
        {
            "overall": str(le.get("overall_category") or "")[:20] or None,
            "origin_fallback": bool(le.get("origin_fallback")),
            "metrics": metrics,
        }
        if metrics
        else None
    )
    return {
        "strategy": strategy,
        "analyzed_at": str(body.get("analysisUTCTimestamp") or "")[:40] or None,
        "final_url": str(lh.get("finalUrl") or lh.get("finalDisplayedUrl") or "")[:2048] or None,
        "scores": scores,
        "lab": lab,
        "field": field_data,
        "lighthouse_version": str(lh.get("lighthouseVersion") or "")[:20] or None,
    }
