"""GA4 and Tag Manager checks (Phase 6, ADR-024): rules MSR-001..MSR-007.

Input is the summary stored on the site audit (``SiteAudit.measurement``); the
rules only flag what the APIs actually returned. Missing data produces no finding.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from webyuz_backend.integrations.google_measurement import ADS_CONVERSION_TAG
from webyuz_backend.webaudit.rules import SiteFinding

MIN_ADS_CLICKS = 100


@dataclass(frozen=True, slots=True)
class MeasurementContext:
    ads_customer_id: str | None
    ads_clicks_28d: int
    has_webpage_conversions: bool


def evaluate_measurement(m: dict[str, Any], ctx: MeasurementContext) -> list[SiteFinding]:
    out: list[SiteFinding] = []
    ga4 = m.get("ga4")
    if ga4:
        prop = f"GA4 {ga4['property_id']}"
        links = ga4.get("ads_links") or []
        if (
            ctx.ads_customer_id
            and not any(link.get("manager") for link in links)
            and ctx.ads_customer_id not in {link.get("customer_id") for link in links}
        ):
            out.append(
                SiteFinding(
                    "MSR-001",
                    "high",
                    prop,
                    {"property": ga4["property_id"], "customer_id": ctx.ads_customer_id},
                )
            )
        if not ga4.get("key_events"):
            out.append(SiteFinding("MSR-002", "high", prop, {"property": ga4["property_id"]}))
        traffic = ga4.get("traffic") or {}
        if (
            traffic.get("rows_complete")
            and ctx.ads_clicks_28d >= MIN_ADS_CLICKS
            and traffic.get("google_cpc_sessions", 0) == 0
        ):
            out.append(
                SiteFinding(
                    "MSR-003",
                    "high",
                    prop,
                    {"clicks": ctx.ads_clicks_28d, "sessions": traffic.get("sessions", 0)},
                )
            )
    gtm_id = m.get("gtm_container_id")
    if m.get("gtm_error") == "container_not_found" and gtm_id:
        out.append(SiteFinding("MSR-004", "medium", gtm_id, {"container": gtm_id}))
    if m.get("gtm_error") == "no_live_version" and gtm_id:
        out.append(SiteFinding("MSR-005", "high", gtm_id, {"container": gtm_id}))
    gtm = m.get("gtm")
    if gtm and gtm.get("live"):
        tags = gtm["live"].get("tags") or []
        ads_tags = [t for t in tags if t.get("type") == ADS_CONVERSION_TAG]
        if ctx.has_webpage_conversions and not ads_tags:
            out.append(
                SiteFinding("MSR-006", "medium", gtm["public_id"], {"container": gtm["public_id"]})
            )
        if ads_tags and all(t.get("paused") for t in ads_tags):
            out.append(
                SiteFinding(
                    "MSR-007",
                    "high",
                    gtm["public_id"],
                    {"container": gtm["public_id"], "count": len(ads_tags)},
                )
            )
    return out
