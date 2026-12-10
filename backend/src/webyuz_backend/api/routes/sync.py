from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Query

from webyuz_backend.api.deps import SessionDep, StateDep
from webyuz_backend.schemas.sync import (
    AccountBudgetOut,
    AccountsOverviewOut,
    AccountSummaryOut,
    AdReportOut,
    AdRowOut,
    BudgetOverviewOut,
    CampaignReportOut,
    CampaignRowOut,
    ConversionActionOut,
    ConversionActionsOut,
    CoverageOut,
    CurrencyTotalsOut,
    KeywordReportOut,
    KeywordRowOut,
    LimitedCampaignOut,
    MetricsOut,
    SearchTermReportOut,
    SearchTermRowOut,
    SyncEnqueueOut,
    SyncJobOut,
    SyncRequest,
    SyncUsageOut,
)
from webyuz_backend.services.budget import budget_overview
from webyuz_backend.services.reports import (
    Coverage,
    Totals,
    accounts_overview,
    ad_report,
    campaign_report,
    conversion_actions,
    keyword_report,
    search_term_report,
)
from webyuz_backend.services.settings import load_settings
from webyuz_backend.services.sync import SyncService, operations_used_24h

router = APIRouter(tags=["sync"])


@router.post("/sync", response_model=SyncEnqueueOut, status_code=202)
def enqueue(body: SyncRequest, session: SessionDep, state: StateDep) -> SyncEnqueueOut:
    r = SyncService(session, state.sync).enqueue(body.account_ids)
    return SyncEnqueueOut(
        queued=len(r.queued),
        job_ids=r.queued,
        skipped_open=r.skipped_open,
        skipped_no_access=r.skipped_no_access,
    )


@router.get("/sync/jobs", response_model=list[SyncJobOut])
def jobs(
    session: SessionDep, state: StateDep, limit: int = Query(50, ge=1, le=500)
) -> list[SyncJobOut]:
    return [
        SyncJobOut.model_validate(j) for j in SyncService(session, state.sync).recent_jobs(limit)
    ]


@router.get("/sync/usage", response_model=SyncUsageOut)
def usage(session: SessionDep) -> SyncUsageOut:
    return SyncUsageOut(
        operations_used_24h=operations_used_24h(session),
        daily_budget=load_settings(session).ads_daily_operation_budget,
    )


def _metrics(t: Totals) -> MetricsOut:
    return MetricsOut(
        impressions=t.impressions,
        clicks=t.clicks,
        cost_micros=t.cost_micros,
        conversions=t.conversions,
        conversions_value_micros=t.conversions_value_micros,
        all_conversions=t.all_conversions,
        ctr=t.ctr,
        average_cpc_micros=t.average_cpc_micros,
        conversion_rate=t.conversion_rate,
        cost_per_conversion_micros=t.cost_per_conversion_micros,
        roas=t.roas,
    )


@router.get("/reports/campaigns", response_model=CampaignReportOut)
def campaigns_report(
    session: SessionDep, account_id: str, date_from: date, date_to: date
) -> CampaignReportOut:
    r = campaign_report(session, account_id, date_from, date_to)
    return CampaignReportOut(
        account_id=r.account.id,
        customer_id=r.account.customer_id,
        account_name=r.account.descriptive_name,
        currency_code=r.account.currency_code,
        time_zone=r.account.time_zone,
        date_from=r.date_from,
        date_to=r.date_to,
        previous_from=r.previous_from,
        previous_to=r.previous_to,
        synced_from=r.synced_from,
        synced_to=r.synced_to,
        coverage_complete=r.coverage_complete,
        last_synced_at=r.account.last_synced_at,
        totals=_metrics(r.totals),
        previous_totals=_metrics(r.previous_totals),
        campaigns=[
            CampaignRowOut(
                campaign_id=row.campaign_id,
                name=row.campaign.name if row.campaign else None,
                status=row.campaign.status if row.campaign else None,
                primary_status=row.campaign.primary_status if row.campaign else None,
                channel_type=row.campaign.channel_type if row.campaign else None,
                bidding_strategy_type=row.campaign.bidding_strategy_type if row.campaign else None,
                budget_amount_micros=row.campaign.budget_amount_micros if row.campaign else None,
                metrics=_metrics(row.totals),
            )
            for row in r.rows
        ],
    )


def _coverage(c: Coverage) -> dict[str, object]:
    return CoverageOut(
        account_id=c.account.id,
        customer_id=c.account.customer_id,
        account_name=c.account.descriptive_name,
        currency_code=c.account.currency_code,
        time_zone=c.account.time_zone,
        date_from=c.date_from,
        date_to=c.date_to,
        synced_from=c.synced_from,
        synced_to=c.synced_to,
        coverage_complete=c.complete,
        last_synced_at=c.account.last_synced_at,
    ).model_dump()


@router.get("/reports/keywords", response_model=KeywordReportOut)
def keywords_report(
    session: SessionDep, account_id: str, date_from: date, date_to: date
) -> KeywordReportOut:
    cov, rows = keyword_report(session, account_id, date_from, date_to)
    return KeywordReportOut(
        **_coverage(cov),
        keywords=[
            KeywordRowOut(
                ad_group_id=r.ad_group_id,
                criterion_id=r.criterion_id,
                text=r.keyword.text if r.keyword else None,
                match_type=r.keyword.match_type if r.keyword else None,
                status=r.keyword.status if r.keyword else None,
                quality_score=r.keyword.quality_score if r.keyword else None,
                campaign_name=r.campaign_name,
                ad_group_name=r.ad_group_name,
                metrics=_metrics(r.totals),
            )
            for r in rows
        ],
    )


@router.get("/reports/search-terms", response_model=SearchTermReportOut)
def search_terms_report(
    session: SessionDep,
    account_id: str,
    date_from: date,
    date_to: date,
    q: str | None = Query(None, max_length=200),
    limit: int = Query(500, ge=1, le=5000),
) -> SearchTermReportOut:
    cov, rows, total = search_term_report(
        session, account_id, date_from, date_to, query=q, limit=limit
    )
    return SearchTermReportOut(
        **_coverage(cov),
        total=total,
        search_terms=[
            SearchTermRowOut(
                search_term=r.search_term,
                campaign_id=r.campaign_id,
                ad_group_id=r.ad_group_id,
                campaign_name=r.campaign_name,
                ad_group_name=r.ad_group_name,
                status=r.status,
                metrics=_metrics(r.totals),
            )
            for r in rows
        ],
    )


@router.get("/reports/ads", response_model=AdReportOut)
def ads_report(session: SessionDep, account_id: str, date_from: date, date_to: date) -> AdReportOut:
    cov, rows = ad_report(session, account_id, date_from, date_to)
    out: list[AdRowOut] = []
    for r in rows:
        a = r.ad
        out.append(
            AdRowOut(
                ad_group_id=r.ad_group_id,
                ad_id=r.ad_id,
                type=a.type if a else None,
                status=a.status if a else None,
                ad_strength=a.ad_strength if a else None,
                approval_status=a.approval_status if a else None,
                review_status=a.review_status if a else None,
                policy_topics=list(a.policy_topics) if a else [],
                final_urls=list(a.final_urls) if a else [],
                headlines=list(a.headlines) if a else [],
                descriptions=list(a.descriptions) if a else [],
                path1=a.path1 if a else None,
                path2=a.path2 if a else None,
                campaign_name=r.campaign_name,
                ad_group_name=r.ad_group_name,
                metrics=_metrics(r.totals),
            )
        )
    return AdReportOut(**_coverage(cov), ads=out)


@router.get("/reports/conversion-actions", response_model=ConversionActionsOut)
def conversion_actions_report(session: SessionDep, account_id: str) -> ConversionActionsOut:
    account, rows = conversion_actions(session, account_id)
    return ConversionActionsOut(
        account_id=account.id,
        customer_id=account.customer_id,
        account_name=account.descriptive_name,
        last_synced_at=account.last_synced_at,
        conversion_actions=[ConversionActionOut.model_validate(c) for c in rows],
    )


@router.get("/reports/budget", response_model=BudgetOverviewOut)
def budget_report(session: SessionDep) -> BudgetOverviewOut:
    return BudgetOverviewOut(
        accounts=[
            AccountBudgetOut(
                account_id=b.account.id,
                customer_id=b.account.customer_id,
                account_name=b.account.descriptive_name,
                client_name=b.client_name,
                currency_code=b.account.currency_code,
                today=b.today,
                days_in_month=b.days_in_month,
                elapsed_days=b.elapsed_days,
                month_covered=b.month_covered,
                mtd_cost_micros=b.mtd_cost_micros,
                projected_micros=b.projected_micros,
                daily_budget_micros=b.daily_budget_micros,
                monthly_budget_micros=b.monthly_budget_micros,
                budget_currency_mismatch=b.budget_currency_mismatch,
                pacing=b.pacing,
                limited_campaigns=[
                    LimitedCampaignOut(
                        campaign_id=c.campaign_id,
                        name=c.name,
                        budget_micros=c.budget_micros,
                        impression_share=round(c.share.impression_share, 3),
                        budget_lost=None
                        if c.share.budget_lost is None
                        else round(c.share.budget_lost, 3),
                    )
                    for c in b.limited
                ],
            )
            for b in budget_overview(session)
        ]
    )


@router.get("/reports/accounts", response_model=AccountsOverviewOut)
def accounts_report(session: SessionDep, date_from: date, date_to: date) -> AccountsOverviewOut:
    o = accounts_overview(session, date_from, date_to)
    return AccountsOverviewOut(
        date_from=o.date_from,
        date_to=o.date_to,
        previous_from=o.previous_from,
        previous_to=o.previous_to,
        accounts=[
            AccountSummaryOut(
                account_id=s.account.id,
                customer_id=s.account.customer_id,
                account_name=s.account.descriptive_name,
                currency_code=s.account.currency_code,
                time_zone=s.account.time_zone,
                last_synced_at=s.account.last_synced_at,
                synced_from=s.synced_from,
                synced_to=s.synced_to,
                coverage_complete=s.complete,
                totals=_metrics(s.totals),
                previous_totals=_metrics(s.previous_totals),
            )
            for s in o.accounts
        ],
        currencies=[
            CurrencyTotalsOut(
                currency_code=g.currency_code,
                accounts=g.accounts,
                incomplete_accounts=g.incomplete_accounts,
                totals=_metrics(g.totals),
                previous_totals=_metrics(g.previous_totals),
            )
            for g in o.currencies
        ],
    )
