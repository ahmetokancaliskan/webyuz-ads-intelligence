"""CMP — campaign rules (with the data synced today; more arrive with Phase 3 GAQL additions)."""

from __future__ import annotations

from collections.abc import Iterator

from webyuz_backend.audit.context import SMART_BIDDING, AuditContext
from webyuz_backend.audit.model import Finding, rule, sample_confidence


def _has_primary_conversion(ctx: AuditContext) -> bool:
    return any(c.status == "ENABLED" and c.primary_for_goal for c in ctx.conversion_actions)


@rule("CMP-007", category="CMP", requires=["conversion_actions"])
def smart_bidding_without_tracking(ctx: AuditContext) -> Iterator[Finding]:
    if _has_primary_conversion(ctx):
        return
    for cid, c in ctx.campaigns.items():
        if c.status == "ENABLED" and c.bidding_strategy_type in SMART_BIDDING:
            yield Finding(
                "CMP-007",
                "campaign",
                cid,
                ctx.campaign_name(cid),
                "critical",
                1.0,
                {"bidding_strategy": c.bidding_strategy_type},
            )


@rule("CMP-008", category="CMP", requires=["campaign_daily"])
def too_few_conversions_for_strategy(ctx: AuditContext) -> Iterator[Finding]:
    if not ctx.coverage_complete:
        return
    for cid, c in ctx.campaigns.items():
        if c.status != "ENABLED" or c.bidding_strategy_type not in SMART_BIDDING:
            continue
        t = ctx.campaign_totals.get(cid)
        if t is None or t.cost_micros == 0:
            continue
        if t.conversions < 15:
            yield Finding(
                "CMP-008",
                "campaign",
                cid,
                ctx.campaign_name(cid),
                "medium",
                0.9,
                {"bidding_strategy": c.bidding_strategy_type, "conversions": t.conversions},
            )


def _enabled_search(ctx: AuditContext) -> list[str]:
    return [
        cid
        for cid, c in ctx.campaigns.items()
        if c.status == "ENABLED" and c.channel_type == "SEARCH"
    ]


@rule("CMP-001", category="CMP", requires=["impression_share", "campaign_daily"])
def budget_lost_impression_share(ctx: AuditContext) -> Iterator[Finding]:
    """Efficient campaigns held back by budget. Only ever a suggestion: budgets are
    never raised automatically."""
    ref = ctx.reference_cpa_micros
    if ref is None:
        return
    for cid in _enabled_search(ctx):
        share = ctx.impression_share.get(cid)
        t = ctx.campaign_totals.get(cid)
        if share is None or share.budget_lost is None or t is None:
            continue
        cpa = t.cost_per_conversion_micros
        if share.budget_lost >= 0.2 and cpa is not None and t.conversions >= 3 and cpa <= ref:
            yield Finding(
                "CMP-001",
                "campaign",
                cid,
                ctx.campaign_name(cid),
                "high",
                sample_confidence(share.impressions, 5000),
                {
                    "budget_lost": round(share.budget_lost, 3),
                    "impression_share": round(share.impression_share, 3),
                    "cpa_micros": cpa,
                    "reference_cpa_micros": ref,
                },
            )


@rule("CMP-002", category="CMP", requires=["impression_share"])
def rank_lost_impression_share(ctx: AuditContext) -> Iterator[Finding]:
    for cid in _enabled_search(ctx):
        share = ctx.impression_share.get(cid)
        if share is None or share.rank_lost is None or share.impressions < 500:
            continue
        if share.rank_lost >= 0.4:
            yield Finding(
                "CMP-002",
                "campaign",
                cid,
                ctx.campaign_name(cid),
                "medium",
                sample_confidence(share.impressions, 5000),
                {
                    "rank_lost": round(share.rank_lost, 3),
                    "impression_share": round(share.impression_share, 3),
                },
            )


@rule("CMP-004", category="CMP", requires=["campaign_settings"])
def search_with_display_expansion(ctx: AuditContext) -> Iterator[Finding]:
    for cid in _enabled_search(ctx):
        if ctx.campaigns[cid].target_content_network is True:
            yield Finding("CMP-004", "campaign", cid, ctx.campaign_name(cid), "medium", 1.0, {})


@rule("CMP-005", category="CMP", requires=["campaign_settings"], version=2)
def presence_or_interest(ctx: AuditContext) -> Iterator[Finding]:
    """Google's default; for a business that serves a defined area, people who only
    show interest in the area are usually wasted clicks."""
    p = ctx.profile
    local = (p is not None and bool(p.target_city or p.service_areas or p.target_districts)) or (
        ctx.sector is not None and ctx.sector.local_service
    )
    for cid, c in ctx.campaigns.items():
        if c.status == "ENABLED" and c.positive_geo_target_type == "PRESENCE_OR_INTEREST":
            yield Finding(
                "CMP-005",
                "campaign",
                cid,
                ctx.campaign_name(cid),
                "high" if local else "medium",
                1.0 if local else 0.7,
                {"local_business": local},
            )
