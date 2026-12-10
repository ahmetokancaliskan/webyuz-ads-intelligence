"""Campaign performance from synced data (no API calls).

Ratios are computed from summed totals (never averaged averages) and are
``None`` when the denominator is zero. Money stays in the account currency.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from webyuz_backend.db.models import (
    Ad,
    AdDailyMetric,
    AdGroup,
    Campaign,
    CampaignDailyMetric,
    ConversionAction,
    GoogleAdsAccount,
    Keyword,
    KeywordDailyMetric,
    SearchTermDailyMetric,
    SyncJob,
)
from webyuz_backend.services.errors import NotFoundError, ServiceError
from webyuz_backend.text import search_key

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


# ---------------------------------------------------------------- keywords / terms


@dataclass(slots=True)
class Coverage:
    account: GoogleAdsAccount
    date_from: date
    date_to: date
    synced_from: date | None
    synced_to: date | None

    @property
    def complete(self) -> bool:
        return (
            self.synced_from is not None
            and self.synced_to is not None
            and self.synced_from <= self.date_from
            and self.synced_to >= self.date_to
        )


def _coverage(session: Session, account_id: str, date_from: date, date_to: date) -> Coverage:
    account = session.get(GoogleAdsAccount, account_id)
    if account is None:
        raise NotFoundError("Reklam hesabı bulunamadı.", code="account_not_found")
    if date_to < date_from:
        raise ServiceError("Bitiş tarihi başlangıçtan önce olamaz.", code="invalid_range")
    if (date_to - date_from).days + 1 > MAX_RANGE_DAYS:
        raise ServiceError("Tarih aralığı en fazla 366 gün olabilir.", code="range_too_long")
    synced_from, synced_to = session.execute(
        select(func.min(SyncJob.date_from), func.max(SyncJob.date_to)).where(
            SyncJob.ads_account_id == account.id,
            SyncJob.kind == "account_sync",
            SyncJob.status == "succeeded",
        )
    ).one()
    return Coverage(account, date_from, date_to, synced_from, synced_to)


@dataclass(slots=True)
class KeywordPerformance:
    keyword: Keyword | None
    ad_group_id: str
    criterion_id: str
    ad_group_name: str | None
    campaign_name: str | None
    totals: Totals


def keyword_report(
    session: Session, account_id: str, date_from: date, date_to: date
) -> tuple[Coverage, list[KeywordPerformance]]:
    cov = _coverage(session, account_id, date_from, date_to)
    m = KeywordDailyMetric
    sums = {
        (g, c): Totals(int(i or 0), int(cl or 0), int(cost or 0), float(cv or 0), int(v or 0))
        for g, c, i, cl, cost, cv, v in session.execute(
            select(
                m.ad_group_id,
                m.criterion_id,
                func.sum(m.impressions),
                func.sum(m.clicks),
                func.sum(m.cost_micros),
                func.sum(m.conversions),
                func.sum(m.conversions_value_micros),
            )
            .where(m.ads_account_id == account_id, m.date >= date_from, m.date <= date_to)
            .group_by(m.ad_group_id, m.criterion_id)
        ).all()
    }
    keywords = {
        (k.ad_group_id, k.criterion_id): k
        for k in session.scalars(select(Keyword).where(Keyword.ads_account_id == account_id))
    }
    groups, campaigns = _names(session, account_id)
    rows: list[KeywordPerformance] = []
    for key in set(keywords) | set(sums):
        k = keywords.get(key)
        group = groups.get(key[0])
        campaign_id = k.campaign_id if k else (group[1] if group else None)
        rows.append(
            KeywordPerformance(
                keyword=k,
                ad_group_id=key[0],
                criterion_id=key[1],
                ad_group_name=group[0] if group else None,
                campaign_name=campaigns.get(campaign_id) if campaign_id else None,
                totals=sums.get(key, Totals()),
            )
        )
    rows.sort(key=lambda r: (-r.totals.cost_micros, -r.totals.impressions, r.criterion_id))
    return cov, rows


def _names(session: Session, account_id: str) -> tuple[dict[str, tuple[str, str]], dict[str, str]]:
    groups = {
        g.ad_group_id: (g.name, g.campaign_id)
        for g in session.scalars(select(AdGroup).where(AdGroup.ads_account_id == account_id))
    }
    campaigns = {
        c.campaign_id: c.name
        for c in session.scalars(select(Campaign).where(Campaign.ads_account_id == account_id))
    }
    return groups, campaigns


@dataclass(slots=True)
class SearchTermPerformance:
    search_term: str
    campaign_id: str
    ad_group_id: str
    campaign_name: str | None
    ad_group_name: str | None
    status: str | None
    totals: Totals


MAX_TERMS = 5000


def search_term_report(
    session: Session,
    account_id: str,
    date_from: date,
    date_to: date,
    *,
    query: str | None = None,
    limit: int = 500,
) -> tuple[Coverage, list[SearchTermPerformance], int]:
    """Returns (coverage, top rows by cost, total matching row count)."""
    cov = _coverage(session, account_id, date_from, date_to)
    m = SearchTermDailyMetric
    stmt = (
        select(
            m.search_term,
            m.campaign_id,
            m.ad_group_id,
            func.max(m.status),
            func.sum(m.impressions),
            func.sum(m.clicks),
            func.sum(m.cost_micros),
            func.sum(m.conversions),
            func.sum(m.conversions_value_micros),
        )
        .where(m.ads_account_id == account_id, m.date >= date_from, m.date <= date_to)
        .group_by(m.search_term, m.campaign_id, m.ad_group_id)
    )
    groups, campaigns = _names(session, account_id)
    needle = search_key(query) if query else ""
    rows: list[SearchTermPerformance] = []
    for term, cid, gid, status, i, cl, cost, cv, v in session.execute(stmt).all():
        if needle and needle not in search_key(term):
            continue
        rows.append(
            SearchTermPerformance(
                search_term=term,
                campaign_id=cid,
                ad_group_id=gid,
                campaign_name=campaigns.get(cid),
                ad_group_name=groups[gid][0] if gid in groups else None,
                status=status,
                totals=Totals(
                    int(i or 0), int(cl or 0), int(cost or 0), float(cv or 0), int(v or 0)
                ),
            )
        )
    rows.sort(key=lambda r: (-r.totals.cost_micros, -r.totals.clicks, r.search_term))
    return cov, rows[: max(1, min(limit, MAX_TERMS))], len(rows)


@dataclass(slots=True)
class AdPerformance:
    ad: Ad | None
    ad_group_id: str
    ad_id: str
    ad_group_name: str | None
    campaign_name: str | None
    totals: Totals


def ad_report(
    session: Session, account_id: str, date_from: date, date_to: date
) -> tuple[Coverage, list[AdPerformance]]:
    """Ads with summed metrics; ads removed since keep their metrics (``ad`` is None)."""
    cov = _coverage(session, account_id, date_from, date_to)
    m = AdDailyMetric
    sums = {
        (g, a): Totals(int(i or 0), int(cl or 0), int(cost or 0), float(cv or 0), int(v or 0))
        for g, a, i, cl, cost, cv, v in session.execute(
            select(
                m.ad_group_id,
                m.ad_id,
                func.sum(m.impressions),
                func.sum(m.clicks),
                func.sum(m.cost_micros),
                func.sum(m.conversions),
                func.sum(m.conversions_value_micros),
            )
            .where(m.ads_account_id == account_id, m.date >= date_from, m.date <= date_to)
            .group_by(m.ad_group_id, m.ad_id)
        ).all()
    }
    ads = {
        (a.ad_group_id, a.ad_id): a
        for a in session.scalars(select(Ad).where(Ad.ads_account_id == account_id))
    }
    groups, campaigns = _names(session, account_id)
    rows: list[AdPerformance] = []
    for key in set(ads) | set(sums):
        a = ads.get(key)
        group = groups.get(key[0])
        campaign_id = a.campaign_id if a else (group[1] if group else None)
        rows.append(
            AdPerformance(
                ad=a,
                ad_group_id=key[0],
                ad_id=key[1],
                ad_group_name=group[0] if group else None,
                campaign_name=campaigns.get(campaign_id) if campaign_id else None,
                totals=sums.get(key, Totals()),
            )
        )
    rows.sort(key=lambda r: (-r.totals.cost_micros, -r.totals.impressions, r.ad_id))
    return cov, rows


def conversion_actions(
    session: Session, account_id: str
) -> tuple[GoogleAdsAccount, list[ConversionAction]]:
    """Conversion action settings as last synced (a snapshot, no date range)."""
    account = session.get(GoogleAdsAccount, account_id)
    if account is None:
        raise NotFoundError("Reklam hesabı bulunamadı.", code="account_not_found")
    rows = list(
        session.scalars(
            select(ConversionAction)
            .where(ConversionAction.ads_account_id == account_id)
            .order_by(ConversionAction.name, ConversionAction.conversion_action_id)
        )
    )
    # Primary (bidding) actions first, then the rest; stable by name.
    rows.sort(key=lambda c: (c.primary_for_goal is not True, search_key(c.name)))
    return account, rows


# ---------------------------------------------------------------- all accounts


@dataclass(slots=True)
class AccountSummary:
    account: GoogleAdsAccount
    synced_from: date | None
    synced_to: date | None
    totals: Totals
    previous_totals: Totals
    date_from: date
    date_to: date

    @property
    def complete(self) -> bool:
        return (
            self.synced_from is not None
            and self.synced_to is not None
            and self.synced_from <= self.date_from
            and self.synced_to >= self.date_to
        )


@dataclass(slots=True)
class CurrencyTotals:
    """Totals of accounts sharing one currency. Different currencies are never summed."""

    currency_code: str | None
    accounts: int
    incomplete_accounts: int
    totals: Totals
    previous_totals: Totals


@dataclass(slots=True)
class AccountsOverview:
    date_from: date
    date_to: date
    previous_from: date
    previous_to: date
    accounts: list[AccountSummary]
    currencies: list[CurrencyTotals]


def _account_sums(session: Session, d1: date, d2: date) -> dict[str, Totals]:
    m = CampaignDailyMetric
    stmt = (
        select(
            m.ads_account_id,
            func.sum(m.impressions),
            func.sum(m.clicks),
            func.sum(m.cost_micros),
            func.sum(m.conversions),
            func.sum(m.conversions_value_micros),
            func.sum(m.all_conversions),
        )
        .where(m.date >= d1, m.date <= d2)
        .group_by(m.ads_account_id)
    )
    return {
        aid: Totals(
            int(i or 0), int(c or 0), int(cost or 0), float(conv or 0), int(v or 0), float(a or 0)
        )
        for aid, i, c, cost, conv, v, a in session.execute(stmt).all()
    }


def accounts_overview(session: Session, date_from: date, date_to: date) -> AccountsOverview:
    """Every reachable (non-manager) ad account side by side, plus per-currency totals."""
    if date_to < date_from:
        raise ServiceError("Bitiş tarihi başlangıçtan önce olamaz.", code="invalid_range")
    span = (date_to - date_from).days + 1
    if span > MAX_RANGE_DAYS:
        raise ServiceError("Tarih aralığı en fazla 366 gün olabilir.", code="range_too_long")
    prev_to = date_from - timedelta(days=1)
    prev_from = prev_to - timedelta(days=span - 1)

    accounts = [
        a
        for a in session.scalars(
            select(GoogleAdsAccount).where(GoogleAdsAccount.is_manager.is_(False))
        )
        if a.access
    ]
    current = _account_sums(session, date_from, date_to)
    previous = _account_sums(session, prev_from, prev_to)
    coverage = {
        aid: (lo, hi)
        for aid, lo, hi in session.execute(
            select(SyncJob.ads_account_id, func.min(SyncJob.date_from), func.max(SyncJob.date_to))
            .where(SyncJob.kind == "account_sync", SyncJob.status == "succeeded")
            .group_by(SyncJob.ads_account_id)
        ).all()
    }
    summaries = [
        AccountSummary(
            account=a,
            synced_from=coverage.get(a.id, (None, None))[0],
            synced_to=coverage.get(a.id, (None, None))[1],
            totals=current.get(a.id, Totals()),
            previous_totals=previous.get(a.id, Totals()),
            date_from=date_from,
            date_to=date_to,
        )
        for a in accounts
    ]
    summaries.sort(
        key=lambda s: (
            s.synced_to is None,
            -s.totals.cost_micros,
            search_key(s.account.descriptive_name or s.account.customer_id),
        )
    )
    groups: dict[str | None, CurrencyTotals] = {}
    for s in summaries:
        if s.synced_to is None:
            continue  # never synced: no figures to add, shown separately
        g = groups.setdefault(
            s.account.currency_code,
            CurrencyTotals(s.account.currency_code, 0, 0, Totals(), Totals()),
        )
        g.accounts += 1
        g.incomplete_accounts += 0 if s.complete else 1
        _add(g.totals, s.totals)
        _add(g.previous_totals, s.previous_totals)
    currencies = sorted(
        groups.values(), key=lambda g: (-g.totals.cost_micros, g.currency_code or "")
    )
    return AccountsOverview(date_from, date_to, prev_from, prev_to, summaries, currencies)
