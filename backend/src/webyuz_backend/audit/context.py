"""Everything a rule may read, loaded once per audit from the local database."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from webyuz_backend.audit.model import DataStream
from webyuz_backend.db.models import (
    Ad,
    AdDailyMetric,
    AdGroup,
    Campaign,
    CampaignDailyMetric,
    Client,
    ClientProfile,
    ConversionAction,
    GoogleAdsAccount,
    Keyword,
    KeywordDailyMetric,
    LocationDailyMetric,
    SearchTermDailyMetric,
    SegmentDailyMetric,
    SyncJob,
)
from webyuz_backend.sectors import SectorDefinition, definition_for
from webyuz_backend.services.reports import Totals
from webyuz_backend.text import search_key

WINDOW_DAYS = 30
HISTORY_DAYS = 90  # converting search terms protected from negatives (ST-009)
SMART_BIDDING = frozenset(
    {"MAXIMIZE_CONVERSIONS", "MAXIMIZE_CONVERSION_VALUE", "TARGET_CPA", "TARGET_ROAS"}
)


@dataclass(slots=True)
class Day:
    date: date
    totals: Totals


@dataclass(slots=True)
class KeywordStat:
    kw: Keyword
    totals: Totals


@dataclass(slots=True)
class TermStat:
    term: str
    campaign_id: str
    ad_group_id: str
    status: str | None
    totals: Totals


@dataclass(slots=True)
class AdStat:
    ad: Ad
    totals: Totals


@dataclass(slots=True)
class ImpressionShare:
    """Search impression share over the window, weighted by estimated eligible
    impressions (impressions / IS per day). Google floors IS at 0.0999 and caps lost
    IS at 0.9001, so values near those bounds are approximate."""

    impression_share: float
    budget_lost: float | None
    rank_lost: float | None
    impressions: int


def impression_share_of(
    rows: list[tuple[int, float | None, float | None, float | None]],
) -> ImpressionShare | None:
    eligible = impressions = 0.0
    budget = rank = 0.0
    budget_w = rank_w = 0.0
    for impr, share, b_lost, r_lost in rows:
        if share is None or share <= 0 or impr <= 0:
            continue
        e = impr / share
        eligible += e
        impressions += impr
        if b_lost is not None:
            budget += b_lost * e
            budget_w += e
        if r_lost is not None:
            rank += r_lost * e
            rank_w += e
    if eligible == 0:
        return None
    return ImpressionShare(
        impression_share=impressions / eligible,
        budget_lost=budget / budget_w if budget_w else None,
        rank_lost=rank / rank_w if rank_w else None,
        impressions=int(impressions),
    )


@dataclass(slots=True)
class SegmentStat:
    date: date
    hour: int
    device: str
    totals: Totals


@dataclass(slots=True)
class AuditContext:
    account: GoogleAdsAccount
    date_from: date
    date_to: date
    synced_from: date | None
    synced_to: date | None
    available: set[DataStream]
    campaigns: dict[str, Campaign]
    ad_groups: dict[str, AdGroup]
    campaign_totals: dict[str, Totals]
    days: list[Day]  # account daily totals, ascending, whole synced history
    keywords: list[KeywordStat]
    terms: list[TermStat]
    converting_terms_90d: set[str]  # search_key of terms with conversions in 90 days
    ads: list[AdStat]
    conversion_actions: list[ConversionAction]
    profile: ClientProfile | None
    sector_code: str | None
    # Built-in or custom sector profile (sectors.py); None without a linked client sector.
    sector: SectorDefinition | None = None
    account_totals: Totals = field(default_factory=Totals)
    # Streams added with sync data version 2 (see services/sync.py).
    impression_share: dict[str, ImpressionShare] = field(default_factory=dict)
    segments: list[SegmentStat] = field(default_factory=list)
    # (view, dimension) -> totals over the window; see LocationDailyMetric.
    locations: dict[tuple[str, str], Totals] = field(default_factory=dict)

    @property
    def currency(self) -> str | None:
        return self.account.currency_code

    @property
    def coverage_complete(self) -> bool:
        return (
            self.synced_from is not None
            and self.synced_to is not None
            and self.synced_from <= self.date_from
            and self.synced_to >= self.date_to
        )

    @property
    def target_cpa_micros(self) -> int | None:
        """The client's target CPA, only when it is in the account currency."""
        p = self.profile
        if p is None or p.target_cpa_micros is None:
            return None
        if p.budget_currency and self.currency and p.budget_currency != self.currency:
            return None  # never compare amounts in different currencies
        return p.target_cpa_micros

    @property
    def monthly_budget_micros(self) -> int | None:
        p = self.profile
        if p is None or p.monthly_budget_micros is None:
            return None
        if p.budget_currency and self.currency and p.budget_currency != self.currency:
            return None
        return p.monthly_budget_micros

    @property
    def reference_cpa_micros(self) -> int | None:
        """Target CPA if set, else the account's own CPA over the window."""
        return self.target_cpa_micros or self.account_totals.cost_per_conversion_micros

    def campaign_name(self, campaign_id: str) -> str:
        c = self.campaigns.get(campaign_id)
        return c.name if c and c.name else campaign_id

    def ad_group_name(self, ad_group_id: str) -> str:
        g = self.ad_groups.get(ad_group_id)
        return g.name if g else ad_group_id

    def enabled_path(self, campaign_id: str, ad_group_id: str | None = None) -> bool:
        c = self.campaigns.get(campaign_id)
        if c is None or c.status != "ENABLED":
            return False
        if ad_group_id is None:
            return True
        g = self.ad_groups.get(ad_group_id)
        return g is not None and g.status == "ENABLED"


def _t(i: Any, c: Any, cost: Any, cv: Any, v: Any) -> Totals:
    return Totals(int(i or 0), int(c or 0), int(cost or 0), float(cv or 0), int(v or 0))


def load_context(session: Session, account: GoogleAdsAccount, date_to: date) -> AuditContext:
    aid = account.id
    date_from = date_to - timedelta(days=WINDOW_DAYS - 1)
    synced_from, synced_to = session.execute(
        select(func.min(SyncJob.date_from), func.max(SyncJob.date_to)).where(
            SyncJob.ads_account_id == aid,
            SyncJob.kind == "account_sync",
            SyncJob.status == "succeeded",
        )
    ).one()
    available: set[DataStream] = set()
    if synced_to is not None:
        # One account sync reads every stream together.
        available = {"campaign_daily", "keywords", "search_terms", "ads", "conversion_actions"}
    v2_from, v2_to = session.execute(
        select(func.min(SyncJob.date_from), func.max(SyncJob.date_to)).where(
            SyncJob.ads_account_id == aid,
            SyncJob.kind == "account_sync",
            SyncJob.status == "succeeded",
            SyncJob.data_version >= 2,
        )
    ).one()
    if v2_to is not None:
        available.add("campaign_settings")
        # Windowed streams only count when synced for the whole window; a sync from
        # before the upgrade has none of them.
        if v2_from is not None and v2_from <= date_from and v2_to >= date_to:
            available |= {"impression_share", "segments", "locations"}

    campaigns = {
        c.campaign_id: c
        for c in session.scalars(select(Campaign).where(Campaign.ads_account_id == aid))
    }
    ad_groups = {
        g.ad_group_id: g
        for g in session.scalars(select(AdGroup).where(AdGroup.ads_account_id == aid))
    }

    m = CampaignDailyMetric
    campaign_totals: dict[str, Totals] = {}
    for cid, i, c, cost, cv, v in session.execute(
        select(
            m.campaign_id,
            func.sum(m.impressions),
            func.sum(m.clicks),
            func.sum(m.cost_micros),
            func.sum(m.conversions),
            func.sum(m.conversions_value_micros),
        )
        .where(m.ads_account_id == aid, m.date >= date_from, m.date <= date_to)
        .group_by(m.campaign_id)
    ).all():
        campaign_totals[cid] = _t(i, c, cost, cv, v)
    days = [
        Day(d, _t(i, c, cost, cv, v))
        for d, i, c, cost, cv, v in session.execute(
            select(
                m.date,
                func.sum(m.impressions),
                func.sum(m.clicks),
                func.sum(m.cost_micros),
                func.sum(m.conversions),
                func.sum(m.conversions_value_micros),
            )
            .where(m.ads_account_id == aid, m.date <= date_to)
            .group_by(m.date)
            .order_by(m.date)
        ).all()
    ]
    account_totals = Totals()
    for t in campaign_totals.values():
        account_totals.impressions += t.impressions
        account_totals.clicks += t.clicks
        account_totals.cost_micros += t.cost_micros
        account_totals.conversions += t.conversions
        account_totals.conversions_value_micros += t.conversions_value_micros

    is_rows: dict[str, list[tuple[int, float | None, float | None, float | None]]] = defaultdict(
        list
    )
    for cid, impr, share, b_lost, r_lost in session.execute(
        select(
            m.campaign_id,
            m.impressions,
            m.search_impression_share,
            m.search_budget_lost_is,
            m.search_rank_lost_is,
        ).where(m.ads_account_id == aid, m.date >= date_from, m.date <= date_to)
    ).all():
        is_rows[cid].append((int(impr), share, b_lost, r_lost))
    impression_share = {
        cid: share_
        for cid, rows in is_rows.items()
        if (share_ := impression_share_of(rows)) is not None
    }

    sg = SegmentDailyMetric
    segments = [
        SegmentStat(
            r.date,
            r.hour,
            r.device,
            _t(r.impressions, r.clicks, r.cost_micros, r.conversions, r.conversions_value_micros),
        )
        for r in session.scalars(
            select(sg).where(sg.ads_account_id == aid, sg.date >= date_from, sg.date <= date_to)
        )
    ]
    lc = LocationDailyMetric
    locations = {
        (view, dim): _t(i, c, cost, cv, v)
        for view, dim, i, c, cost, cv, v in session.execute(
            select(
                lc.view,
                lc.dimension,
                func.sum(lc.impressions),
                func.sum(lc.clicks),
                func.sum(lc.cost_micros),
                func.sum(lc.conversions),
                func.sum(lc.conversions_value_micros),
            )
            .where(lc.ads_account_id == aid, lc.date >= date_from, lc.date <= date_to)
            .group_by(lc.view, lc.dimension)
        ).all()
    }

    k = KeywordDailyMetric
    kw_sums = {
        (g, cr): _t(i, c, cost, cv, v)
        for g, cr, i, c, cost, cv, v in session.execute(
            select(
                k.ad_group_id,
                k.criterion_id,
                func.sum(k.impressions),
                func.sum(k.clicks),
                func.sum(k.cost_micros),
                func.sum(k.conversions),
                func.sum(k.conversions_value_micros),
            )
            .where(k.ads_account_id == aid, k.date >= date_from, k.date <= date_to)
            .group_by(k.ad_group_id, k.criterion_id)
        ).all()
    }
    keywords = [
        KeywordStat(kw, kw_sums.get((kw.ad_group_id, kw.criterion_id), Totals()))
        for kw in session.scalars(select(Keyword).where(Keyword.ads_account_id == aid))
    ]

    s = SearchTermDailyMetric
    terms = [
        TermStat(term, cid, gid, status, _t(i, c, cost, cv, v))
        for term, cid, gid, status, i, c, cost, cv, v in session.execute(
            select(
                s.search_term,
                s.campaign_id,
                s.ad_group_id,
                func.max(s.status),
                func.sum(s.impressions),
                func.sum(s.clicks),
                func.sum(s.cost_micros),
                func.sum(s.conversions),
                func.sum(s.conversions_value_micros),
            )
            .where(s.ads_account_id == aid, s.date >= date_from, s.date <= date_to)
            .group_by(s.search_term, s.campaign_id, s.ad_group_id)
        ).all()
    ]
    converting = {
        search_key(term)
        for (term,) in session.execute(
            select(s.search_term)
            .where(
                s.ads_account_id == aid,
                s.date >= date_to - timedelta(days=HISTORY_DAYS - 1),
                s.date <= date_to,
            )
            .group_by(s.search_term)
            .having(func.sum(s.conversions) > 0)
        ).all()
    }

    a = AdDailyMetric
    ad_sums = {
        (g, ad): _t(i, c, cost, cv, v)
        for g, ad, i, c, cost, cv, v in session.execute(
            select(
                a.ad_group_id,
                a.ad_id,
                func.sum(a.impressions),
                func.sum(a.clicks),
                func.sum(a.cost_micros),
                func.sum(a.conversions),
                func.sum(a.conversions_value_micros),
            )
            .where(a.ads_account_id == aid, a.date >= date_from, a.date <= date_to)
            .group_by(a.ad_group_id, a.ad_id)
        ).all()
    }
    ads = [
        AdStat(ad, ad_sums.get((ad.ad_group_id, ad.ad_id), Totals()))
        for ad in session.scalars(select(Ad).where(Ad.ads_account_id == aid))
    ]
    conversion_actions = list(
        session.scalars(select(ConversionAction).where(ConversionAction.ads_account_id == aid))
    )
    profile = session.scalar(select(ClientProfile).where(ClientProfile.ads_account_id == aid))
    sector_code = None
    if profile is not None:
        client = session.get(Client, profile.client_id)
        sector_code = client.sector_code if client else None

    return AuditContext(
        account=account,
        date_from=date_from,
        date_to=date_to,
        synced_from=synced_from,
        synced_to=synced_to,
        available=available,
        campaigns=campaigns,
        ad_groups=ad_groups,
        campaign_totals=campaign_totals,
        days=days,
        keywords=keywords,
        terms=terms,
        converting_terms_90d=converting,
        ads=ads,
        conversion_actions=conversion_actions,
        profile=profile,
        sector_code=sector_code,
        sector=definition_for(session, sector_code),
        account_totals=account_totals,
        impression_share=impression_share,
        segments=segments,
        locations=locations,
    )


def group_by[K, V](items: list[V], key: Callable[[V], K]) -> dict[K, list[V]]:
    out: dict[K, list[V]] = defaultdict(list)
    for it in items:
        out[key(it)].append(it)
    return out
