"""Budget analysis: month-to-date pacing per account against the linked client's
monthly budget, daily campaign budgets and impression share lost to budget.

Everything stays in each account's own currency; nothing is converted or summed
across currencies. Read-only: budgets are never changed from here."""

from __future__ import annotations

import calendar
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from webyuz_backend.audit.context import WINDOW_DAYS, ImpressionShare, impression_share_of
from webyuz_backend.db.base import utcnow
from webyuz_backend.db.models import (
    Campaign,
    CampaignDailyMetric,
    Client,
    ClientProfile,
    GoogleAdsAccount,
    SyncJob,
)
from webyuz_backend.services.sync import account_today

MIN_PACING_DAYS = 5  # a projection from fewer elapsed days is too noisy


@dataclass(slots=True)
class LimitedCampaign:
    campaign_id: str
    name: str
    budget_micros: int | None
    share: ImpressionShare


@dataclass(slots=True)
class AccountBudget:
    account: GoogleAdsAccount
    client_name: str | None
    today: date
    month_start: date
    days_in_month: int
    elapsed_days: int
    month_covered: bool  # the synced range includes the whole month so far
    mtd_cost_micros: int
    projected_micros: int | None
    daily_budget_micros: int  # enabled campaigns, as configured
    monthly_budget_micros: int | None  # client profile, account currency only
    budget_currency_mismatch: bool
    limited: list[LimitedCampaign] = field(default_factory=list)

    @property
    def pacing(self) -> float | None:
        if self.projected_micros is None or not self.monthly_budget_micros:
            return None
        return self.projected_micros / self.monthly_budget_micros


def budget_overview(session: Session, now: datetime | None = None) -> list[AccountBudget]:
    now = now or utcnow()
    accounts = [
        a
        for a in session.scalars(
            select(GoogleAdsAccount).where(GoogleAdsAccount.is_manager.is_(False))
        )
        if a.access
    ]
    coverage = {
        aid: (lo, hi)
        for aid, lo, hi in session.execute(
            select(SyncJob.ads_account_id, func.min(SyncJob.date_from), func.max(SyncJob.date_to))
            .where(SyncJob.kind == "account_sync", SyncJob.status == "succeeded")
            .group_by(SyncJob.ads_account_id)
        ).all()
    }
    out: list[AccountBudget] = []
    for a in accounts:
        if a.id not in coverage:
            continue  # never synced: nothing to analyse
        out.append(_account_budget(session, a, coverage[a.id], now))
    out.sort(key=lambda b: (-(b.pacing or 0), -b.mtd_cost_micros))
    return out


def _account_budget(
    session: Session,
    a: GoogleAdsAccount,
    cov: tuple[date | None, date | None],
    now: datetime,
) -> AccountBudget:
    today = account_today(a, now)
    month_start = today.replace(day=1)
    days_in_month = calendar.monthrange(today.year, today.month)[1]
    elapsed = today.day
    m = CampaignDailyMetric
    mtd = int(
        session.scalar(
            select(func.coalesce(func.sum(m.cost_micros), 0)).where(
                m.ads_account_id == a.id, m.date >= month_start, m.date <= today
            )
        )
        or 0
    )
    lo, hi = cov
    covered = lo is not None and hi is not None and lo <= month_start and hi >= today
    projected = (
        round(mtd / elapsed * days_in_month) if covered and elapsed >= MIN_PACING_DAYS else None
    )
    campaigns = list(
        session.scalars(
            select(Campaign).where(Campaign.ads_account_id == a.id, Campaign.status == "ENABLED")
        )
    )
    daily = sum(c.budget_amount_micros or 0 for c in campaigns)

    profile = session.scalar(select(ClientProfile).where(ClientProfile.ads_account_id == a.id))
    client = session.get(Client, profile.client_id) if profile else None
    monthly = profile.monthly_budget_micros if profile else None
    mismatch = bool(
        profile
        and monthly is not None
        and profile.budget_currency
        and a.currency_code
        and profile.budget_currency != a.currency_code
    )

    window_from = today - timedelta(days=WINDOW_DAYS - 1)
    limited: list[LimitedCampaign] = []
    for c in campaigns:
        if c.channel_type != "SEARCH":
            continue
        rows = [
            (int(i), s, b, r)
            for i, s, b, r in session.execute(
                select(
                    m.impressions,
                    m.search_impression_share,
                    m.search_budget_lost_is,
                    m.search_rank_lost_is,
                ).where(
                    m.ads_account_id == a.id,
                    m.campaign_id == c.campaign_id,
                    m.date >= window_from,
                    m.date <= today,
                )
            ).all()
        ]
        share = impression_share_of(rows)
        if share is not None and share.budget_lost is not None and share.budget_lost >= 0.1:
            limited.append(LimitedCampaign(c.campaign_id, c.name, c.budget_amount_micros, share))
    limited.sort(key=lambda x: -(x.share.budget_lost or 0))

    return AccountBudget(
        account=a,
        client_name=client.name if client else None,
        today=today,
        month_start=month_start,
        days_in_month=days_in_month,
        elapsed_days=elapsed,
        month_covered=covered,
        mtd_cost_micros=mtd,
        projected_micros=projected,
        daily_budget_micros=daily,
        monthly_budget_micros=None if mismatch else monthly,
        budget_currency_mismatch=mismatch,
        limited=limited,
    )
