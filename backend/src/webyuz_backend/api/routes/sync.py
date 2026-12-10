from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Query

from webyuz_backend.api.deps import SessionDep, StateDep
from webyuz_backend.schemas.sync import (
    CampaignReportOut,
    CampaignRowOut,
    MetricsOut,
    SyncEnqueueOut,
    SyncJobOut,
    SyncRequest,
    SyncUsageOut,
)
from webyuz_backend.services.reports import Totals, campaign_report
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
