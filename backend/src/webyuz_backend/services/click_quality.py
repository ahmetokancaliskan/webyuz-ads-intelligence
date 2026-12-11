"""Click quality analysis from synced invalid click data (Phase 8, ADR-028).

What this module can and cannot say:

* Google already filters the clicks it considers invalid and does not charge
  for them (``metrics.invalid_clicks``). A high invalid click rate therefore
  shows how exposed a campaign is to low-quality traffic; it does not prove
  that the billed clicks are fraudulent, and a low rate does not prove the
  opposite.
* The Google Ads API exposes no IP address of the people who click, so no
  signal here is about a person or an IP address.
* Thresholds are heuristics recorded in ADR-028, not Google figures. Every
  signal carries the numbers it was computed from.

Rate = invalid / (clicks + invalid), the definition of ``invalid_click_rate``
(clicks are the non-filtered clicks). Ratios come from summed counts.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, timedelta
from statistics import median

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from webyuz_backend.db.models import (
    Campaign,
    GoogleAdsAccount,
    InvalidClickDailyMetric,
    SyncJob,
)
from webyuz_backend.services.errors import NotFoundError, ServiceError

MAX_RANGE_DAYS = 366

# Heuristic thresholds (ADR-028). A rate is judged only above a minimum volume.
ACCOUNT_MIN_TOTAL = 100
CAMPAIGN_MIN_TOTAL = 50
DAY_MIN_TOTAL = 30
DAY_MIN_INVALID = 10
RATE_MEDIUM = 0.08
RATE_HIGH = 0.15
CAMPAIGN_RATIO = 2.0  # campaign rate at least this multiple of the account rate
CAMPAIGN_MIN_RATE = 0.10
SPIKE_RATIO = 2.0
SPIKE_MIN_DELTA = 0.10
TREND_MIN_DELTA = 0.05

# Exclude IP addresses (support.google.com/google-ads/answer/2456098):
# campaign-level exclusions are not available for Video, Hotel, App,
# Performance Max and Smart Display campaigns; account-level exclusions
# (CustomerNegativeCriterion.ip_block, up to 500) cover every campaign.
IP_CAMPAIGN_LEVEL = frozenset({"SEARCH", "SHOPPING", "DISPLAY"})
IP_ACCOUNT_ONLY = frozenset({"VIDEO", "HOTEL", "MULTI_CHANNEL", "PERFORMANCE_MAX"})


def ip_exclusion_level(channel_type: str | None) -> str:
    """``campaign`` (campaign or account level), ``account`` (account level only)
    or ``unknown`` (not stated for this campaign type in the sources)."""
    if channel_type in IP_CAMPAIGN_LEVEL:
        return "campaign"
    if channel_type in IP_ACCOUNT_ONLY:
        return "account"
    return "unknown"


@dataclass(slots=True)
class Counts:
    clicks: int = 0
    invalid_clicks: int = 0

    @property
    def total(self) -> int:
        return self.clicks + self.invalid_clicks

    @property
    def rate(self) -> float | None:
        return self.invalid_clicks / self.total if self.total else None

    def add(self, clicks: int, invalid: int) -> None:
        self.clicks += clicks
        self.invalid_clicks += invalid


@dataclass(slots=True)
class DayPoint:
    date: date
    counts: Counts


@dataclass(slots=True)
class CampaignQuality:
    campaign_id: str
    campaign: Campaign | None
    counts: Counts

    @property
    def ip_exclusion(self) -> str:
        return ip_exclusion_level(self.campaign.channel_type if self.campaign else None)


@dataclass(slots=True)
class Signal:
    code: str
    severity: str  # info | medium | high
    campaign_id: str | None = None
    date: date | None = None
    values: dict[str, float | int | str | bool | None] = field(default_factory=dict)


@dataclass(slots=True)
class ClickQualityReport:
    account: GoogleAdsAccount
    date_from: date
    date_to: date
    previous_from: date
    previous_to: date
    synced_from: date | None
    synced_to: date | None
    stream_status: str | None  # latest succeeded sync: ok | unavailable | None
    stream_error: str | None
    totals: Counts
    previous_totals: Counts
    days: list[DayPoint]
    campaigns: list[CampaignQuality]
    signals: list[Signal]

    @property
    def coverage_complete(self) -> bool:
        return (
            self.synced_from is not None
            and self.synced_to is not None
            and self.synced_from <= self.date_from
            and self.synced_to >= self.date_to
        )


def _by_campaign_and_day(
    session: Session, account_id: str, d1: date, d2: date
) -> list[tuple[str, date, int, int]]:
    m = InvalidClickDailyMetric
    stmt = select(m.campaign_id, m.date, m.clicks, m.invalid_clicks).where(
        m.ads_account_id == account_id, m.date >= d1, m.date <= d2
    )
    return [(c, d, int(k), int(i)) for c, d, k, i in session.execute(stmt).all()]


def _sum(rows: list[tuple[str, date, int, int]]) -> Counts:
    total = Counts()
    for _, _, clicks, invalid in rows:
        total.add(clicks, invalid)
    return total


def _signals(
    totals: Counts,
    previous: Counts,
    days: list[DayPoint],
    campaigns: list[CampaignQuality],
) -> list[Signal]:
    out: list[Signal] = []
    rate = totals.rate
    if rate is not None and totals.total >= ACCOUNT_MIN_TOTAL and rate >= RATE_MEDIUM:
        out.append(
            Signal(
                "CQ-001",
                "high" if rate >= RATE_HIGH else "medium",
                values={"rate": rate, "invalid": totals.invalid_clicks, "total": totals.total},
            )
        )
    prev_rate = previous.rate
    if (
        rate is not None
        and prev_rate is not None
        and totals.total >= ACCOUNT_MIN_TOTAL
        and previous.total >= ACCOUNT_MIN_TOTAL
        and rate - prev_rate >= TREND_MIN_DELTA
    ):
        out.append(Signal("CQ-002", "medium", values={"rate": rate, "previous_rate": prev_rate}))
    for c in campaigns:
        c_rate = c.counts.rate
        if c_rate is None or c.counts.total < CAMPAIGN_MIN_TOTAL or c_rate < CAMPAIGN_MIN_RATE:
            continue
        if rate is not None and rate > 0 and c_rate < CAMPAIGN_RATIO * rate:
            continue
        values: dict[str, float | int | str | bool | None] = {
            "rate": c_rate,
            "account_rate": rate,
            "invalid": c.counts.invalid_clicks,
            "total": c.counts.total,
        }
        out.append(Signal("CQ-003", "medium", campaign_id=c.campaign_id, values=values))
        camp = c.campaign
        if camp is not None and (camp.target_search_network or camp.target_content_network):
            out.append(
                Signal(
                    "CQ-004",
                    "info",
                    campaign_id=c.campaign_id,
                    values={
                        "rate": c_rate,
                        "search_partners": bool(camp.target_search_network),
                        "display_network": bool(camp.target_content_network),
                    },
                )
            )
    judged = [p.counts.rate for p in days if p.counts.total >= DAY_MIN_TOTAL]
    rates = [r for r in judged if r is not None]
    if len(rates) >= 7:  # a baseline needs at least a week of judged days
        base = median(rates)
        threshold = max(base * SPIKE_RATIO, base + SPIKE_MIN_DELTA)
        for p in days:
            r = p.counts.rate
            if (
                r is not None
                and p.counts.total >= DAY_MIN_TOTAL
                and p.counts.invalid_clicks >= DAY_MIN_INVALID
                and r >= threshold
            ):
                out.append(
                    Signal(
                        "CQ-005",
                        "medium",
                        date=p.date,
                        values={"rate": r, "baseline": base, "invalid": p.counts.invalid_clicks},
                    )
                )
    order = {"high": 0, "medium": 1, "info": 2}
    out.sort(key=lambda s: (order[s.severity], s.code))
    return out


def click_quality_report(
    session: Session, account_id: str, date_from: date, date_to: date
) -> ClickQualityReport:
    account = session.get(GoogleAdsAccount, account_id)
    if account is None:
        raise NotFoundError("Reklam hesabı bulunamadı.", code="account_not_found")
    if date_to < date_from:
        raise ServiceError("Bitiş tarihi başlangıçtan önce olamaz.", code="invalid_range")
    span = (date_to - date_from).days + 1
    if span > MAX_RANGE_DAYS:
        raise ServiceError("Tarih aralığı en fazla 366 gün olabilir.", code="range_too_long")
    prev_to = date_from - timedelta(days=1)
    prev_from = prev_to - timedelta(days=span - 1)

    rows = _by_campaign_and_day(session, account.id, date_from, date_to)
    totals = _sum(rows)
    previous = _sum(_by_campaign_and_day(session, account.id, prev_from, prev_to))

    per_day: dict[date, Counts] = {}
    per_campaign: dict[str, Counts] = {}
    for cid, d, clicks, invalid in rows:
        per_day.setdefault(d, Counts()).add(clicks, invalid)
        per_campaign.setdefault(cid, Counts()).add(clicks, invalid)
    days = [
        DayPoint(
            date_from + timedelta(days=i), per_day.get(date_from + timedelta(days=i), Counts())
        )
        for i in range(span)
    ]
    known = {
        c.campaign_id: c
        for c in session.scalars(select(Campaign).where(Campaign.ads_account_id == account.id))
    }
    campaigns = [CampaignQuality(cid, known.get(cid), c) for cid, c in per_campaign.items()]
    campaigns.sort(
        key=lambda c: (-c.counts.invalid_clicks, c.campaign.name if c.campaign else c.campaign_id)
    )

    synced_from, synced_to = session.execute(
        select(func.min(SyncJob.date_from), func.max(SyncJob.date_to)).where(
            SyncJob.ads_account_id == account.id,
            SyncJob.kind == "account_sync",
            SyncJob.status == "succeeded",
            SyncJob.invalid_clicks_status == "ok",
        )
    ).one()
    latest = session.scalars(
        select(SyncJob)
        .where(
            SyncJob.ads_account_id == account.id,
            SyncJob.kind == "account_sync",
            SyncJob.status == "succeeded",
        )
        .order_by(SyncJob.finished_at.desc())
        .limit(1)
    ).first()
    return ClickQualityReport(
        account=account,
        date_from=date_from,
        date_to=date_to,
        previous_from=prev_from,
        previous_to=prev_to,
        synced_from=synced_from,
        synced_to=synced_to,
        stream_status=latest.invalid_clicks_status if latest else None,
        stream_error=latest.invalid_clicks_error if latest else None,
        totals=totals,
        previous_totals=previous,
        days=days,
        campaigns=campaigns,
        signals=_signals(totals, previous, days, campaigns),
    )
