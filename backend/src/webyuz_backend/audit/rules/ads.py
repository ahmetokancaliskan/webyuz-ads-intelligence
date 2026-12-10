"""AD — ad rules."""

from __future__ import annotations

from collections.abc import Iterator

from webyuz_backend.audit import lexicon
from webyuz_backend.audit.context import AdStat, AuditContext, group_by
from webyuz_backend.audit.model import Evidence, Finding, Severity, rule
from webyuz_backend.text import search_key

RSA = "RESPONSIVE_SEARCH_AD"


def _active(ctx: AuditContext) -> list[AdStat]:
    return [
        a
        for a in ctx.ads
        if a.ad.status == "ENABLED" and ctx.enabled_path(a.ad.campaign_id, a.ad.ad_group_id)
    ]


def _f(ctx: AuditContext, a: AdStat, rule_id: str, sev: Severity, ev: Evidence) -> Finding:
    head = a.ad.headlines[0] if a.ad.headlines else a.ad.ad_id
    label = f"{head} · {ctx.ad_group_name(a.ad.ad_group_id)}"
    return Finding(rule_id, "ad", f"{a.ad.ad_group_id}~{a.ad.ad_id}", label, sev, 1.0, ev)


@rule("AD-001", category="AD", requires=["ads"])
def disapproved(ctx: AuditContext) -> Iterator[Finding]:
    for a in _active(ctx):
        if a.ad.approval_status == "DISAPPROVED":
            yield _f(ctx, a, "AD-001", "critical", {"topics": ", ".join(a.ad.policy_topics)})


@rule("AD-002", category="AD", requires=["ads"])
def limited(ctx: AuditContext) -> Iterator[Finding]:
    for a in _active(ctx):
        if a.ad.approval_status in ("APPROVED_LIMITED", "AREA_OF_INTEREST_ONLY"):
            yield _f(ctx, a, "AD-002", "medium", {"topics": ", ".join(a.ad.policy_topics)})


@rule("AD-003", category="AD", requires=["ads"])
def few_headlines(ctx: AuditContext) -> Iterator[Finding]:
    for a in _active(ctx):
        n = len({search_key(h) for h in a.ad.headlines})
        if a.ad.type == RSA and n < 8:
            yield _f(ctx, a, "AD-003", "medium", {"headlines": n})


@rule("AD-004", category="AD", requires=["ads"])
def few_descriptions(ctx: AuditContext) -> Iterator[Finding]:
    for a in _active(ctx):
        n = len({search_key(d) for d in a.ad.descriptions})
        if a.ad.type == RSA and n < 3:
            yield _f(ctx, a, "AD-004", "low", {"descriptions": n})


@rule("AD-005", category="AD", requires=["ads"])
def weak_ad_strength(ctx: AuditContext) -> Iterator[Finding]:
    for a in _active(ctx):
        if a.ad.ad_strength in ("POOR", "AVERAGE"):
            sev: Severity = "medium" if a.ad.ad_strength == "POOR" else "low"
            yield _f(ctx, a, "AD-005", sev, {"ad_strength": a.ad.ad_strength})


@rule("AD-006", category="AD", requires=["ads"])
def repeated_headlines(ctx: AuditContext) -> Iterator[Finding]:
    for a in _active(ctx):
        keys = [search_key(h) for h in a.ad.headlines]
        dupes = len(keys) - len(set(keys))
        if dupes > 0:
            yield _f(ctx, a, "AD-006", "low", {"duplicates": dupes})


@rule("AD-015", category="AD", requires=["ads"])
def no_call_to_action(ctx: AuditContext) -> Iterator[Finding]:
    for a in _active(ctx):
        heads = a.ad.headlines
        if a.ad.type == RSA and heads and not any(lexicon.match("cta", h) for h in heads):
            yield _f(ctx, a, "AD-015", "low", {"headlines": len(heads)})


@rule("AD-016", category="AD", requires=["ads"])
def weakest_ad_in_group(ctx: AuditContext) -> Iterator[Finding]:
    for _gid, ads in group_by(_active(ctx), lambda a: a.ad.ad_group_id).items():
        eligible = [a for a in ads if a.totals.impressions >= 1000]
        if len(eligible) < 2:
            continue

        def cvr(a: AdStat) -> float:
            return a.totals.conversion_rate or 0.0

        def ctr(a: AdStat) -> float:
            return a.totals.ctr or 0.0

        worst_ctr = min(eligible, key=ctr)
        worst_cvr = min(eligible, key=cvr)
        best_ctr = max(ctr(a) for a in eligible)
        if worst_ctr is worst_cvr and ctr(worst_ctr) < best_ctr:
            yield _f(
                ctx,
                worst_ctr,
                "AD-016",
                "low",
                {
                    "ctr": round(ctr(worst_ctr), 4),
                    "best_ctr": round(best_ctr, 4),
                    "impressions": worst_ctr.totals.impressions,
                },
            )
