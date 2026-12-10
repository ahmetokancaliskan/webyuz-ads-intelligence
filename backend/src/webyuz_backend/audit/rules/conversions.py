"""CNV — conversion measurement rules."""

from __future__ import annotations

from collections.abc import Iterator

from webyuz_backend.audit.context import AuditContext, group_by
from webyuz_backend.audit.model import Finding, rule
from webyuz_backend.db.models import ConversionAction

WEAK_PRIMARY = {"PAGE_VIEW", "ENGAGEMENT"}


def _enabled(ctx: AuditContext) -> list[ConversionAction]:
    return [c for c in ctx.conversion_actions if c.status == "ENABLED"]


@rule("CNV-001", category="CNV", requires=["conversion_actions"])
def no_conversion_action(ctx: AuditContext) -> Iterator[Finding]:
    if not _enabled(ctx):
        yield Finding(
            "CNV-001",
            "account",
            ctx.account.id,
            ctx.account.descriptive_name or ctx.account.customer_id,
            "critical",
            1.0,
            {"actions_total": len(ctx.conversion_actions)},
        )


@rule("CNV-002", category="CNV", requires=["campaign_daily"])
def no_recent_conversions(ctx: AuditContext) -> Iterator[Finding]:
    days = [d for d in ctx.days if d.date >= ctx.date_from]
    if not ctx.coverage_complete or not days:
        return
    last_conv = max((d.date for d in days if d.totals.conversions > 0), default=None)
    since = [d for d in days if last_conv is None or d.date > last_conv]
    clicks = sum(d.totals.clicks for d in since)
    gap = (ctx.date_to - last_conv).days if last_conv else len(days)
    if gap > 14 and clicks >= 200:
        yield Finding(
            "CNV-002",
            "account",
            ctx.account.id,
            ctx.account.descriptive_name or ctx.account.customer_id,
            "high",
            0.8,
            {
                "days_without": gap,
                "clicks": clicks,
                "last_conversion": last_conv.isoformat() if last_conv else None,
            },
        )


@rule("CNV-003", category="CNV", requires=["conversion_actions"])
def weak_primary_action(ctx: AuditContext) -> Iterator[Finding]:
    for c in _enabled(ctx):
        if c.primary_for_goal and c.category in WEAK_PRIMARY:
            yield Finding(
                "CNV-003",
                "conversion_action",
                c.conversion_action_id,
                c.name,
                "high",
                0.9,
                {"category": c.category},
            )


@rule("CNV-004", category="CNV", requires=["conversion_actions"])
def duplicate_primary_actions(ctx: AuditContext) -> Iterator[Finding]:
    primaries = [c for c in _enabled(ctx) if c.primary_for_goal and c.category]
    for category, items in group_by(primaries, lambda c: c.category).items():
        if len(items) > 1:
            yield Finding(
                "CNV-004",
                "conversion_action",
                f"category~{category}",
                ", ".join(sorted(c.name for c in items)),
                "high",
                0.6,  # a suspicion: two primary actions may count the same conversion
                {
                    "category": category,
                    "actions": len(items),
                    "many_per_click": any(c.counting_type == "MANY_PER_CLICK" for c in items),
                },
            )


@rule("CNV-005", category="CNV", requires=["conversion_actions"])
def purchase_with_default_value(ctx: AuditContext) -> Iterator[Finding]:
    for c in _enabled(ctx):
        if c.category == "PURCHASE" and c.always_use_default_value:
            yield Finding(
                "CNV-005",
                "conversion_action",
                c.conversion_action_id,
                c.name,
                "medium",
                0.9,
                # Its own currency, which may differ from the account's.
                {
                    "default_value_micros": c.default_value_micros,
                    "currency": c.default_currency_code,
                },
            )
