"""DT — device and hour of day (account time zone). Scored under BUD (budget efficiency)."""

from __future__ import annotations

from collections.abc import Iterator

from webyuz_backend.audit.context import AuditContext, SegmentStat
from webyuz_backend.audit.model import Finding, rule, sample_confidence
from webyuz_backend.services.reports import Totals

WEEKDAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")


def _sum(rows: list[SegmentStat]) -> Totals:
    t = Totals()
    for r in rows:
        t.impressions += r.totals.impressions
        t.clicks += r.totals.clicks
        t.cost_micros += r.totals.cost_micros
        t.conversions += r.totals.conversions
        t.conversions_value_micros += r.totals.conversions_value_micros
    return t


def _by_device(ctx: AuditContext) -> dict[str, Totals]:
    out: dict[str, list[SegmentStat]] = {}
    for s in ctx.segments:
        out.setdefault(s.device, []).append(s)
    return {k: _sum(v) for k, v in out.items()}


def _by_hour(ctx: AuditContext) -> dict[int, Totals]:
    out: dict[int, list[SegmentStat]] = {}
    for s in ctx.segments:
        out.setdefault(s.hour, []).append(s)
    return {k: _sum(v) for k, v in out.items()}


@rule("DT-001", category="BUD", requires=["segments"])
def mobile_cpa_high(ctx: AuditContext) -> Iterator[Finding]:
    dev = _by_device(ctx)
    mobile, desktop = dev.get("MOBILE"), dev.get("DESKTOP")
    if mobile is None or desktop is None or mobile.conversions < 5 or desktop.conversions < 5:
        return
    m_cpa, d_cpa = mobile.cost_per_conversion_micros, desktop.cost_per_conversion_micros
    if m_cpa is not None and d_cpa is not None and m_cpa >= 1.5 * d_cpa:
        yield Finding(
            "DT-001",
            "device",
            "MOBILE",
            "MOBILE",
            "medium",
            sample_confidence(mobile.conversions, 20),
            {"cpa_micros": m_cpa, "desktop_cpa_micros": d_cpa, "conversions": mobile.conversions},
        )


@rule("DT-002", category="BUD", requires=["segments"])
def tablet_without_conversions(ctx: AuditContext) -> Iterator[Finding]:
    ref = ctx.reference_cpa_micros
    tablet = _by_device(ctx).get("TABLET")
    if ref is None or tablet is None:
        return
    if tablet.conversions == 0 and tablet.clicks >= 10 and tablet.cost_micros >= ref:
        yield Finding(
            "DT-002",
            "device",
            "TABLET",
            "TABLET",
            "low",
            sample_confidence(tablet.clicks, 50),
            {"cost_micros": tablet.cost_micros, "clicks": tablet.clicks},
            impact_low_micros=tablet.cost_micros // 2,
            impact_high_micros=tablet.cost_micros,
        )


@rule("DT-003", category="BUD", requires=["segments"])
def costly_hours(ctx: AuditContext) -> Iterator[Finding]:
    avg = ctx.account_totals.cost_per_conversion_micros
    if avg is None:
        return
    for hour, t in sorted(_by_hour(ctx).items()):
        if t.clicks < 30:
            continue
        cpa = t.cost_per_conversion_micros
        bad = cpa >= 2 * avg if cpa is not None else t.cost_micros >= 2 * avg
        if bad:
            yield Finding(
                "DT-003",
                "hour",
                str(hour),
                f"{hour:02d}:00–{(hour + 1) % 24:02d}:00",
                "medium",
                sample_confidence(t.clicks, 150),
                {
                    "cpa_micros": cpa,
                    "average_cpa_micros": avg,
                    "cost_micros": t.cost_micros,
                    "clicks": t.clicks,
                },
            )


def _is_open(hours: dict[str, list[dict[str, str]]], weekday: int, hour: int) -> bool:
    start, end = f"{hour:02d}:00", f"{hour + 1:02d}:00"
    return any(r["open"] < end and r["close"] > start for r in hours.get(WEEKDAYS[weekday], []))


@rule("DT-006", category="BUD", requires=["segments"])
def spend_outside_business_hours(ctx: AuditContext) -> Iterator[Finding]:
    """Some advertisers want ads when closed (forms, calls next day): a medium,
    lower-confidence finding the user can reject."""
    hours = ctx.profile.business_hours if ctx.profile else None
    if not hours or not ctx.segments:
        return
    closed = [s for s in ctx.segments if not _is_open(hours, s.date.weekday(), s.hour)]
    total = sum(s.totals.cost_micros for s in ctx.segments)
    t = _sum(closed)
    if total == 0 or t.clicks < 20:
        return
    share = t.cost_micros / total
    if share >= 0.1:
        yield Finding(
            "DT-006",
            "account",
            ctx.account.id,
            ctx.account.descriptive_name or ctx.account.customer_id,
            "medium",
            0.6,
            {
                "share": round(share, 3),
                "cost_micros": t.cost_micros,
                "conversions": round(t.conversions, 2),
            },
        )
