"""LOC — where the traffic comes from (country level; finer levels need more data)."""

from __future__ import annotations

from collections.abc import Iterator

from webyuz_backend.audit.context import AuditContext
from webyuz_backend.audit.model import Finding, rule, sample_confidence
from webyuz_backend.services.reports import Totals


def _share(ctx: AuditContext, view: str, dimension: str) -> tuple[Totals, int] | None:
    rows = {dim: t for (v, dim), t in ctx.locations.items() if v == view}
    part = rows.get(dimension)
    total = sum(t.cost_micros for t in rows.values())
    if part is None or total == 0:
        return None
    return part, total


def _account(ctx: AuditContext) -> tuple[str, str]:
    return ctx.account.id, ctx.account.descriptive_name or ctx.account.customer_id


@rule("LOC-001", category="LOC", requires=["locations"])
def traffic_outside_targets(ctx: AuditContext) -> Iterator[Finding]:
    hit = _share(ctx, "user_location", "not_targeted")
    if hit is None:
        return
    part, total = hit
    share = part.cost_micros / total
    if share >= 0.1 and part.clicks >= 30:
        eid, label = _account(ctx)
        yield Finding(
            "LOC-001",
            "account",
            eid,
            label,
            "high" if part.conversions == 0 else "medium",
            sample_confidence(part.clicks, 150),
            {
                "share": round(share, 3),
                "cost_micros": part.cost_micros,
                "clicks": part.clicks,
                "conversions": round(part.conversions, 2),
            },
            impact_low_micros=part.cost_micros // 4 if part.conversions else part.cost_micros // 2,
            impact_high_micros=part.cost_micros // 2 if part.conversions else part.cost_micros,
        )


@rule("LOC-005", category="LOC", requires=["locations"])
def interest_based_spend(ctx: AuditContext) -> Iterator[Finding]:
    hit = _share(ctx, "geographic", "AREA_OF_INTEREST")
    if hit is None:
        return
    part, total = hit
    share = part.cost_micros / total
    if share >= 0.2 and part.clicks >= 30:
        eid, label = _account(ctx)
        yield Finding(
            "LOC-005",
            "account",
            eid,
            label,
            "medium",
            sample_confidence(part.clicks, 150),
            {
                "share": round(share, 3),
                "cost_micros": part.cost_micros,
                "conversions": round(part.conversions, 2),
            },
        )
