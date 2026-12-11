"""ST — search term rules. Converting terms are never proposed as negatives (ST-009)."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass

from webyuz_backend.audit import lexicon
from webyuz_backend.audit.context import AuditContext, TermStat
from webyuz_backend.audit.model import Finding, Severity, rule, sample_confidence
from webyuz_backend.sectors import contains_phrase
from webyuz_backend.services.reports import Totals
from webyuz_backend.text import search_key

EXCLUDED = {"EXCLUDED", "ADDED_EXCLUDED"}


@dataclass(slots=True)
class _Term:
    term: str
    key: str
    campaigns: set[str]
    status: set[str]
    totals: Totals


def _by_term(ctx: AuditContext) -> list[_Term]:
    """Terms summed across ad groups; already-excluded terms are left out."""
    out: dict[str, _Term] = {}
    for t in ctx.terms:
        if t.status in EXCLUDED:
            continue
        key = search_key(t.term)
        cur = out.get(key)
        if cur is None:
            cur = out[key] = _Term(t.term, key, set(), set(), Totals())
        cur.campaigns.add(t.campaign_id)
        if t.status:
            cur.status.add(t.status)
        _add(cur.totals, t)
    return list(out.values())


def _add(acc: Totals, t: TermStat) -> None:
    acc.impressions += t.totals.impressions
    acc.clicks += t.totals.clicks
    acc.cost_micros += t.totals.cost_micros
    acc.conversions += t.totals.conversions
    acc.conversions_value_micros += t.totals.conversions_value_micros


def _protected(ctx: AuditContext, term: _Term) -> bool:
    return term.totals.conversions > 0 or term.key in ctx.converting_terms_90d


def _lexicon_rule(
    ctx: AuditContext,
    rule_id: str,
    kind: str,
    severity: Severity,
    allowed: tuple[str, ...] = (),
) -> Iterator[Finding]:
    for term in _by_term(ctx):
        hit = lexicon.match(kind, term.term)
        if hit is None or term.totals.clicks == 0 or _protected(ctx, term):
            continue
        if allowed and contains_phrase(term.term, allowed):
            continue  # a legitimate offer in this sector (e.g. "ücretsiz keşif")
        yield Finding(
            rule_id,
            "search_term",
            term.key,
            term.term,
            severity,
            0.8,
            {"matched": hit, "cost_micros": term.totals.cost_micros, "clicks": term.totals.clicks},
            impact_low_micros=term.totals.cost_micros // 2,
            impact_high_micros=term.totals.cost_micros,
        )


@rule("ST-001", category="ST", requires=["search_terms"])
def job_seekers(ctx: AuditContext) -> Iterator[Finding]:
    return _lexicon_rule(ctx, "ST-001", "job", "high")


@rule("ST-002", category="ST", requires=["search_terms"], version=2)
def free_seekers(ctx: AuditContext) -> Iterator[Finding]:
    allowed = ctx.sector.free_allowed if ctx.sector else ()
    return _lexicon_rule(ctx, "ST-002", "free", "medium", allowed)


@rule("ST-003", category="ST", requires=["search_terms"], version=2)
def informational(ctx: AuditContext) -> Iterator[Finding]:
    allowed = ctx.sector.info_allowed if ctx.sector else ()
    return _lexicon_rule(ctx, "ST-003", "info", "low", allowed)


@rule("ST-008", category="ST", requires=["search_terms"])
def sector_irrelevant(ctx: AuditContext) -> Iterator[Finding]:
    """Search terms off-topic for the client's sector (sector profile phrases).
    Needs a client with a sector linked to the account; otherwise finds nothing."""
    if ctx.sector is None or not ctx.sector.irrelevant:
        return
    for term in _by_term(ctx):
        hit = contains_phrase(term.term, ctx.sector.irrelevant)
        if hit is None or term.totals.clicks == 0 or _protected(ctx, term):
            continue
        yield Finding(
            "ST-008",
            "search_term",
            term.key,
            term.term,
            "medium",
            0.8,
            {
                "matched": hit,
                "sector": ctx.sector_code,
                "cost_micros": term.totals.cost_micros,
                "clicks": term.totals.clicks,
            },
            impact_low_micros=term.totals.cost_micros // 2,
            impact_high_micros=term.totals.cost_micros,
        )


@rule("ST-006", category="ST", requires=["search_terms"])
def costly_term_without_conversions(ctx: AuditContext) -> Iterator[Finding]:
    ref = ctx.reference_cpa_micros
    if ref is None:
        return
    for term in _by_term(ctx):
        t = term.totals
        if t.clicks >= 10 and t.cost_micros >= ref and not _protected(ctx, term):
            yield Finding(
                "ST-006",
                "search_term",
                term.key,
                term.term,
                "high",
                sample_confidence(t.clicks, 50),
                {"cost_micros": t.cost_micros, "clicks": t.clicks, "threshold_micros": ref},
                impact_low_micros=t.cost_micros // 2,
                impact_high_micros=t.cost_micros,
            )


@rule("ST-007", category="ST", requires=["search_terms", "keywords"])
def keyword_opportunity(ctx: AuditContext) -> Iterator[Finding]:
    ref = ctx.reference_cpa_micros
    existing = {search_key(k.kw.text) for k in ctx.keywords}
    for term in _by_term(ctx):
        t = term.totals
        cpa = t.cost_per_conversion_micros
        if (
            t.conversions >= 2
            and term.key not in existing
            and "ADDED" not in term.status
            and (ref is None or (cpa is not None and cpa <= ref))
        ):
            yield Finding(
                "ST-007",
                "search_term",
                term.key,
                term.term,
                "medium",
                sample_confidence(t.conversions, 10),
                {"conversions": t.conversions, "cpa_micros": cpa},
            )


@rule("ST-009", category="ST", requires=["search_terms"])
def protected_converting_terms(ctx: AuditContext) -> Iterator[Finding]:
    """Terms that look negative-worthy but converted: tell the user why no negative is proposed."""
    for term in _by_term(ctx):
        if not _protected(ctx, term):
            continue
        hit = (
            lexicon.match("job", term.term)
            or lexicon.match("free", term.term)
            or lexicon.match("info", term.term)
        )
        if hit:
            yield Finding(
                "ST-009",
                "search_term",
                term.key,
                term.term,
                "info",
                1.0,
                {"matched": hit, "conversions": term.totals.conversions},
            )


@rule("ST-010", category="ST", requires=["search_terms", "campaign_daily"])
def hidden_terms_share(ctx: AuditContext) -> Iterator[Finding]:
    term_clicks: dict[str, int] = {}
    for t in ctx.terms:
        term_clicks[t.campaign_id] = term_clicks.get(t.campaign_id, 0) + t.totals.clicks
    for cid, totals in ctx.campaign_totals.items():
        c = ctx.campaigns.get(cid)
        if c is None or c.channel_type != "SEARCH" or totals.clicks < 100:
            continue
        share = term_clicks.get(cid, 0) / totals.clicks
        if share < 0.5:
            yield Finding(
                "ST-010",
                "campaign",
                cid,
                ctx.campaign_name(cid),
                "info",
                1.0,
                {"visible_share": round(share, 3), "clicks": totals.clicks},
            )
