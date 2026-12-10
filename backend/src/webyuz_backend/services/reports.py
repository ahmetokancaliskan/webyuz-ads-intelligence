"""Campaign performance from synced data (no API calls).

Ratios are computed from summed totals (never averaged averages) and are
``None`` when the denominator is zero. Money stays in the account currency.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from webyuz_backend.db.models import Campaign, CampaignDailyMetric, GoogleAdsAccount, SyncJob
from webyuz_backend.services.errors import NotFoundError, ServiceError

MAX_RANGE_DAYS = 366


@dataclass(slots=True)
class Totals:
    impressions: int = 0
    clicks: int = 0
    cost_micros: int = 0
    conversions: float = 0.0
    conversions_value_micros: int = 0
    all_conversions: float = 0.0

    @property
    def ctr(self) -> float | None:
        return self.clicks / self.impressions if self.impressions else None

    @property
    def average_cpc_micros(self) -> int | None:
        return round(self.cost_micros / self.clicks) if self.clicks else None

    @property
    def conversion_rate(self) -> float | None:
        return self.conversions / self.clicks if self.clicks else None

    @property
    def cost_per_conversion_micros(self) -> int | None:
        return round(self.cost_micros / self.conversions) if self.conversions else None

    @property
    def roas(self) -> float | None:
        return self.conversions_value_micros / self.cost_micros if self.cost_micros else None


@dataclass(slots=True)
class CampaignPerformance:
    campaign: Campaign | None
    campaign_id: str
    totals: Totals


@dataclass(slots=True)
class CampaignReport:
    account: GoogleAdsAccount
    date_from: date
    date_to: date
    previous_from: date
    previous_to: date
    rows: list[CampaignPerformance]
    totals: Totals
    previous_totals: Totals
    synced_from: date | None
    synced_to: date | None

    @property
    def coverage_complete(self) -> bool:
        return (
            self.synced_from is not None
            and self.synced_to is not None
            and self.synced_from <= self.date_from
            and self.synced_to >= self.date_to
        )


def _sums(session: Session, account_id: str, d1: date, d2: date) -> dict[str, Totals]:
    m = CampaignDailyMetric
    stmt = (
        select(
            m.campaign_id,
            func.sum(m.impressions),
            func.sum(m.clicks),
            func.sum(m.cost_micros),
            func.sum(m.conversions),
            func.sum(m.conversions_value_micros),
            func.sum(m.all_conversions),
        )
        .where(m.ads_account_id == account_id, m.date >= d1, m.date <= d2)
        .group_by(m.campaign_id)
    )
    return {
        cid: Totals(
            int(i or 0), int(c or 0), int(cost or 0), float(conv or 0), int(v or 0), float(a or 0)
        )
        for cid, i, c, cost, conv, v, a in session.execute(stmt).all()
    }


def _add(a: Totals, b: Totals) -> None:
    a.impressions += b.impressions
    a.clicks += b.clicks
    a.cost_micros += b.cost_micros
    a.conversions += b.conversions
    a.conversions_value_micros += b.conversions_value_micros
    a.all_conversions += b.all_conversions


def campaign_report(
    session: Session, account_id: str, date_from: date, date_to: date
) -> CampaignReport:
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

    current = _sums(session, account.id, date_from, date_to)
    previous = _sums(session, account.id, prev_from, prev_to)
    campaigns = {
        c.campaign_id: c
        for c in session.scalars(select(Campaign).where(Campaign.ads_account_id == account.id))
    }
    rows: list[CampaignPerformance] = []
    totals, prev_totals = Totals(), Totals()
    for cid, c in campaigns.items():
        rows.append(CampaignPerformance(c, cid, current.get(cid, Totals())))
    for cid, t in current.items():
        if cid not in campaigns:  # metrics for a campaign not in the latest listing
            rows.append(CampaignPerformance(None, cid, t))
        _add(totals, t)
    for t in previous.values():
        _add(prev_totals, t)
    rows.sort(
        key=lambda r: (-r.totals.cost_micros, r.campaign.name if r.campaign else r.campaign_id)
    )

    synced_from, synced_to = session.execute(
        select(func.min(SyncJob.date_from), func.max(SyncJob.date_to)).where(
            SyncJob.ads_account_id == account.id,
            SyncJob.kind == "account_sync",
            SyncJob.status == "succeeded",
        )
    ).one()
    return CampaignReport(
        account=account,
        date_from=date_from,
        date_to=date_to,
        previous_from=prev_from,
        previous_to=prev_to,
        rows=rows,
        totals=totals,
        previous_totals=prev_totals,
        synced_from=synced_from,
        synced_to=synced_to,
    )
