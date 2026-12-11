"""Meta Ads audit signals (Phase 8, ADR-031).

Deterministic heuristics over data the app actually read from Meta (account
status, campaign objective and effective status, daily impressions, clicks and
spend). No conversion, reach or audience data is used because none is read.
Thresholds are starting points and are listed in ``ADR-031`` for calibration.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Any

# Objectives whose ads are bought for clicks or actions after a click. Awareness,
# engagement, video and reach objectives are excluded from click-based signals.
CLICK_OBJECTIVES = frozenset(
    {
        "OUTCOME_TRAFFIC",
        "OUTCOME_SALES",
        "OUTCOME_LEADS",
        "LINK_CLICKS",
        "CONVERSIONS",
        "LEAD_GENERATION",
        "PRODUCT_CATALOG_SALES",
    }
)
HIGH_STATUS = frozenset({2, 3, 101})  # DISABLED, UNSETTLED, CLOSED
MEDIUM_STATUS = frozenset({7, 8, 9, 100})  # risk review, settlement, grace, closing

NO_CLICK_MIN_IMPRESSIONS = 1000
LOW_CTR_MIN_IMPRESSIONS = 5000
LOW_CTR_RATIO = 0.5
HIGH_CPC_MIN_CLICKS = 50
HIGH_CPC_RATIO = 2.0
STOPPED_MIN_IMPRESSIONS = 1000
STOPPED_QUIET_DAYS = 3
STOPPED_MIN_RANGE_DAYS = 7
CONCENTRATION_SHARE = 0.8
CONCENTRATION_MIN_CAMPAIGNS = 3

_SEVERITY_ORDER = {"high": 0, "medium": 1, "info": 2}


@dataclass(frozen=True, slots=True)
class CampaignFacts:
    campaign_id: str
    objective: str | None
    effective_status: str | None
    impressions: int
    clicks: int
    spend_micros: int
    days: dict[date, int] = field(default_factory=dict)  # impressions per day


@dataclass(frozen=True, slots=True)
class MetaSignal:
    code: str
    severity: str
    campaign_id: str | None
    values: dict[str, Any]


def meta_signals(
    *,
    account_status: int | None,
    impressions: int,
    clicks: int,
    spend_micros: int,
    campaigns: list[CampaignFacts],
    date_from: date,
    date_to: date,
    coverage_complete: bool,
) -> list[MetaSignal]:
    out: list[MetaSignal] = []
    if account_status in HIGH_STATUS:
        out.append(MetaSignal("MA-001", "high", None, {"status": account_status}))
    elif account_status in MEDIUM_STATUS:
        out.append(MetaSignal("MA-001", "medium", None, {"status": account_status}))

    account_ctr = clicks / impressions if impressions else None
    account_cpc = spend_micros // clicks if clicks else None
    for c in campaigns:
        click_goal = (c.objective or "") in CLICK_OBJECTIVES
        if (
            click_goal
            and c.clicks == 0
            and c.spend_micros > 0
            and (c.impressions >= NO_CLICK_MIN_IMPRESSIONS)
        ):
            out.append(
                MetaSignal(
                    "MA-002",
                    "medium",
                    c.campaign_id,
                    {"impressions": c.impressions, "spend_micros": c.spend_micros},
                )
            )
        elif (
            click_goal
            and account_ctr
            and c.impressions >= LOW_CTR_MIN_IMPRESSIONS
            and c.clicks / c.impressions < LOW_CTR_RATIO * account_ctr
        ):
            out.append(
                MetaSignal(
                    "MA-003",
                    "medium",
                    c.campaign_id,
                    {"ctr": c.clicks / c.impressions, "account_ctr": account_ctr},
                )
            )
        if (
            account_cpc
            and c.clicks >= HIGH_CPC_MIN_CLICKS
            and c.spend_micros // c.clicks >= HIGH_CPC_RATIO * account_cpc
        ):
            out.append(
                MetaSignal(
                    "MA-004",
                    "medium",
                    c.campaign_id,
                    {"cpc_micros": c.spend_micros // c.clicks, "account_cpc_micros": account_cpc},
                )
            )
        stopped = _delivery_stopped(c, date_from, date_to, coverage_complete)
        if stopped is not None:
            out.append(
                MetaSignal(
                    "MA-005", "medium", c.campaign_id, {"last_delivery": stopped.isoformat()}
                )
            )

    spenders = sorted((c for c in campaigns if c.spend_micros > 0), key=lambda c: -c.spend_micros)
    total = sum(c.spend_micros for c in spenders)
    if len(spenders) >= CONCENTRATION_MIN_CAMPAIGNS and total:
        share = spenders[0].spend_micros / total
        if share >= CONCENTRATION_SHARE:
            out.append(MetaSignal("MA-006", "info", spenders[0].campaign_id, {"share": share}))

    out.sort(key=lambda s: (_SEVERITY_ORDER[s.severity], s.code, s.campaign_id or ""))
    return out


def _delivery_stopped(
    c: CampaignFacts, date_from: date, date_to: date, coverage_complete: bool
) -> date | None:
    """Last day with impressions, when an ACTIVE campaign went quiet at the end."""
    if c.effective_status != "ACTIVE" or not coverage_complete:
        return None
    if (date_to - date_from).days + 1 < STOPPED_MIN_RANGE_DAYS:
        return None
    if c.impressions < STOPPED_MIN_IMPRESSIONS:
        return None
    quiet_from = date_to - timedelta(days=STOPPED_QUIET_DAYS - 1)
    if any(n > 0 for d, n in c.days.items() if d >= quiet_from):
        return None
    active = [d for d, n in c.days.items() if n > 0 and d < quiet_from]
    return max(active) if active else None
