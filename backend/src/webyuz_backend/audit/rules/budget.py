"""BUD — budget pacing and anomaly rules (account level, from daily campaign totals)."""

from __future__ import annotations

import calendar
import statistics
from collections.abc import Iterator
from datetime import timedelta

from webyuz_backend.audit.context import AuditContext, Day
from webyuz_backend.audit.model import Finding, rule
from webyuz_backend.services.reports import Totals

CONVERSION_LAG_DAYS = 3


def _label(ctx: AuditContext) -> str:
    return ctx.account.descriptive_name or ctx.account.customer_id


def _sum(days: list[Day]) -> Totals:
    t = Totals()
    for d in days:
        t.impressions += d.totals.impressions
        t.clicks += d.totals.clicks
        t.cost_micros += d.totals.cost_micros
        t.conversions += d.totals.conversions
        t.conversions_value_micros += d.totals.conversions_value_micros
    return t


def _span(ctx: AuditContext, start_offset: int, length: int) -> list[Day] | None:
    """``length`` days ending ``start_offset`` days before date_to; None unless fully synced."""
    end = ctx.date_to - timedelta(days=start_offset)
    start = end - timedelta(days=length - 1)
    if ctx.synced_from is None or ctx.synced_to is None:
        return None
    if ctx.synced_from > start or ctx.synced_to < end:
        return None
    return [d for d in ctx.days if start <= d.date <= end]


def _pacing(ctx: AuditContext) -> tuple[int, int, int] | None:
    """(month-to-date cost, projected month cost, budget) or None when unknown."""
    budget = ctx.monthly_budget_micros
    if budget is None:
        return None
    today = ctx.date_to
    first = today.replace(day=1)
    elapsed = (today - first).days + 1
    if elapsed < 5:
        return None  # too early in the month to project
    span = _span(ctx, 0, elapsed)
    if span is None:
        return None
    mtd = _sum(span).cost_micros
    days_in_month = calendar.monthrange(today.year, today.month)[1]
    return mtd, round(mtd / elapsed * days_in_month), budget


@rule("BUD-001", category="BUD", requires=["campaign_daily"])
def overspend_risk(ctx: AuditContext) -> Iterator[Finding]:
    p = _pacing(ctx)
    if p and p[1] > p[2] * 1.05:
        mtd, projected, budget = p
        yield Finding(
            "BUD-001",
            "account",
            ctx.account.id,
            _label(ctx),
            "high",
            0.8,
            {"mtd_micros": mtd, "projected_micros": projected, "budget_micros": budget},
            impact_low_micros=(projected - budget) // 2,
            impact_high_micros=projected - budget,
        )


@rule("BUD-002", category="BUD", requires=["campaign_daily"])
def underspend(ctx: AuditContext) -> Iterator[Finding]:
    p = _pacing(ctx)
    if p and p[1] < p[2] * 0.8:
        mtd, projected, budget = p
        yield Finding(
            "BUD-002",
            "account",
            ctx.account.id,
            _label(ctx),
            "low",
            0.8,
            {"mtd_micros": mtd, "projected_micros": projected, "budget_micros": budget},
        )


@rule("BUD-003", category="BUD", requires=["campaign_daily"])
def daily_spend_anomaly(ctx: AuditContext) -> Iterator[Finding]:
    # The last full day is yesterday (today is still running).
    last = _span(ctx, 1, 1)
    history = _span(ctx, 2, 28) or _span(ctx, 2, 14)
    if not last or history is None or len(history) < 14:
        return
    costs = [d.totals.cost_micros for d in history]
    med = statistics.median(costs)
    mad = statistics.median(abs(c - med) for c in costs)
    if med <= 0:
        return
    day = last[0]
    limit = med + 3 * max(mad, med * 0.1)  # a flat history must not flag tiny moves
    if day.totals.cost_micros > limit:
        yield Finding(
            "BUD-003",
            "account",
            f"{ctx.account.id}~{day.date.isoformat()}",
            f"{_label(ctx)} · {day.date.isoformat()}",
            "high",
            0.8,
            {
                "date": day.date.isoformat(),
                "cost_micros": day.totals.cost_micros,
                "median_micros": int(med),
                "limit_micros": int(limit),
            },
        )


def _recent_vs_before(ctx: AuditContext, offset: int = 0) -> tuple[Totals, Totals, int] | None:
    """Last 7 days vs the 28 (or 14) before; the int is the comparison span in days
    (days without any metric row still count: they were synced and had no traffic)."""
    recent = _span(ctx, offset, 7)
    if recent is None:
        return None
    for days in (28, 14):
        before = _span(ctx, offset + 7, days)
        if before is not None:
            return _sum(recent), _sum(before), days
    return None


@rule("BUD-004", category="BUD", requires=["campaign_daily"])
def cpc_jump(ctx: AuditContext) -> Iterator[Finding]:
    r = _recent_vs_before(ctx)
    if r is None:
        return
    recent, before, _n = r
    a, b = recent.average_cpc_micros, before.average_cpc_micros
    if recent.clicks >= 50 and a is not None and b is not None and a >= b * 1.4:
        yield Finding(
            "BUD-004",
            "account",
            ctx.account.id,
            _label(ctx),
            "medium",
            0.8,
            {"cpc_7d_micros": a, "cpc_before_micros": b},
        )


@rule("BUD-005", category="BUD", requires=["campaign_daily"])
def ctr_drop(ctx: AuditContext) -> Iterator[Finding]:
    r = _recent_vs_before(ctx)
    if r is None:
        return
    recent, before, _n = r
    a, b = recent.ctr, before.ctr
    if recent.impressions >= 1000 and a is not None and b is not None and a <= b * 0.6:
        yield Finding(
            "BUD-005",
            "account",
            ctx.account.id,
            _label(ctx),
            "medium",
            0.8,
            {"ctr_7d": round(a, 4), "ctr_before": round(b, 4)},
        )


@rule("BUD-006", category="BUD", requires=["campaign_daily"])
def conversion_drop(ctx: AuditContext) -> Iterator[Finding]:
    # Skip the newest days: conversions arrive late.
    r = _recent_vs_before(ctx, CONVERSION_LAG_DAYS)
    if r is None:
        return
    recent, before, n = r
    expected = before.conversions / n * 7
    if expected >= 5 and recent.conversions <= expected * 0.5:
        yield Finding(
            "BUD-006",
            "account",
            ctx.account.id,
            _label(ctx),
            "high",
            0.8,
            {"conversions_7d": round(recent.conversions, 2), "expected": round(expected, 2)},
        )


@rule("BUD-007", category="BUD", requires=["campaign_daily"])
def cpa_drift(ctx: AuditContext) -> Iterator[Finding]:
    cur = _span(ctx, 0, 30)
    prev = _span(ctx, 30, 30)
    if cur is None or prev is None:
        return
    a, b = _sum(cur), _sum(prev)
    ca, cb = a.cost_per_conversion_micros, b.cost_per_conversion_micros
    if a.conversions >= 5 and ca is not None and cb is not None and ca >= cb * 1.3:
        yield Finding(
            "BUD-007",
            "account",
            ctx.account.id,
            _label(ctx),
            "medium",
            0.8,
            {"cpa_micros": ca, "cpa_before_micros": cb},
        )
