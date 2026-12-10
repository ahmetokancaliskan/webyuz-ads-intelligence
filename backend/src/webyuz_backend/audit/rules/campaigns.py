"""CMP — campaign rules (with the data synced today; more arrive with Phase 3 GAQL additions)."""

from __future__ import annotations

from collections.abc import Iterator

from webyuz_backend.audit.context import SMART_BIDDING, AuditContext
from webyuz_backend.audit.model import Finding, rule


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
