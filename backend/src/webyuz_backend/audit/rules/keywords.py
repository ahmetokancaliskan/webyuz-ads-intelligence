"""KW — keyword rules."""

from __future__ import annotations

from collections.abc import Iterator

from webyuz_backend.audit.context import AuditContext, KeywordStat, group_by
from webyuz_backend.audit.model import Finding, rule, sample_confidence
from webyuz_backend.text import search_key


def _active(ctx: AuditContext) -> list[KeywordStat]:
    return [
        k
        for k in ctx.keywords
        if k.kw.status == "ENABLED" and ctx.enabled_path(k.kw.campaign_id, k.kw.ad_group_id)
    ]


def _label(ctx: AuditContext, text: str, ad_group_id: str) -> str:
    return f"{text} · {ctx.ad_group_name(ad_group_id)}"


@rule("KW-001", category="KW", requires=["keywords"])
def costly_without_conversions(ctx: AuditContext) -> Iterator[Finding]:
    """High spend, no conversion, enough clicks to judge."""
    ref = ctx.reference_cpa_micros
    if ref is None:
        return  # no target and no account CPA: cannot tell what "costly" means
    threshold = 2 * ref
    for k in _active(ctx):
        t = k.totals
        if t.conversions == 0 and t.clicks >= 30 and t.cost_micros >= threshold:
            yield Finding(
                "KW-001",
                "keyword",
                f"{k.kw.ad_group_id}~{k.kw.criterion_id}",
                _label(ctx, k.kw.text, k.kw.ad_group_id),
                "high",
                sample_confidence(t.clicks, 100),
                {
                    "cost_micros": t.cost_micros,
                    "clicks": t.clicks,
                    "threshold_micros": threshold,
                    "uses_target_cpa": ctx.target_cpa_micros is not None,
                },
                impact_low_micros=t.cost_micros // 2,
                impact_high_micros=t.cost_micros,
            )


@rule("KW-002", category="KW", requires=["keywords"])
def cpa_far_above_target(ctx: AuditContext) -> Iterator[Finding]:
    target = ctx.target_cpa_micros
    if target is None:
        return
    for k in _active(ctx):
        t = k.totals
        cpa = t.cost_per_conversion_micros
        if t.conversions >= 3 and cpa is not None and cpa >= 1.5 * target:
            excess = int((cpa - target) * t.conversions)
            yield Finding(
                "KW-002",
                "keyword",
                f"{k.kw.ad_group_id}~{k.kw.criterion_id}",
                _label(ctx, k.kw.text, k.kw.ad_group_id),
                "high",
                sample_confidence(t.conversions, 15),
                {"cpa_micros": cpa, "target_cpa_micros": target, "conversions": t.conversions},
                impact_low_micros=excess // 2,
                impact_high_micros=excess,
            )


@rule("KW-004", category="KW", requires=["keywords"])
def low_quality_score(ctx: AuditContext) -> Iterator[Finding]:
    for k in _active(ctx):
        qs = k.kw.quality_score
        if qs is not None and qs <= 4 and k.totals.impressions >= 300:
            yield Finding(
                "KW-004",
                "keyword",
                f"{k.kw.ad_group_id}~{k.kw.criterion_id}",
                _label(ctx, k.kw.text, k.kw.ad_group_id),
                "medium",
                sample_confidence(k.totals.impressions, 1000),
                {"quality_score": qs, "impressions": k.totals.impressions},
            )


@rule("KW-008", category="KW", requires=["keywords"])
def duplicate_in_campaign(ctx: AuditContext) -> Iterator[Finding]:
    groups = group_by(
        _active(ctx), lambda k: (k.kw.campaign_id, search_key(k.kw.text), k.kw.match_type)
    )
    for (cid, text, match), items in groups.items():
        ad_groups = sorted({k.kw.ad_group_id for k in items})
        if len(ad_groups) > 1:
            yield Finding(
                "KW-008",
                "keyword",
                f"{cid}~{text}~{match}",
                f"{items[0].kw.text} · {ctx.campaign_name(cid)}",
                "medium",
                1.0,
                {"ad_groups": len(ad_groups), "match_type": match},
            )


@rule("KW-009", category="KW", requires=["keywords"])
def overlapping_across_campaigns(ctx: AuditContext) -> Iterator[Finding]:
    groups = group_by(_active(ctx), lambda k: search_key(k.kw.text))
    for text, items in groups.items():
        campaigns = sorted({k.kw.campaign_id for k in items})
        if len(campaigns) > 1:
            yield Finding(
                "KW-009",
                "keyword",
                text,
                items[0].kw.text,
                "medium",
                0.8,
                {"campaigns": len(campaigns)},
            )


@rule("KW-014", category="KW", requires=["keywords"])
def no_impressions(ctx: AuditContext) -> Iterator[Finding]:
    if not ctx.coverage_complete:
        return  # zero impressions only means something over a fully synced window
    for k in _active(ctx):
        if k.totals.impressions == 0:
            yield Finding(
                "KW-014",
                "keyword",
                f"{k.kw.ad_group_id}~{k.kw.criterion_id}",
                _label(ctx, k.kw.text, k.kw.ad_group_id),
                "low",
                0.9,
                {"days": (ctx.date_to - ctx.date_from).days + 1},
            )
