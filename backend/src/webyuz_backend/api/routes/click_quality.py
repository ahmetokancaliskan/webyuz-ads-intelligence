from __future__ import annotations

from datetime import date
from typing import Literal, cast

from fastapi import APIRouter

from webyuz_backend.api.deps import SessionDep
from webyuz_backend.schemas.click_quality import (
    ClickCampaignOut,
    ClickCountsOut,
    ClickDayOut,
    ClickQualityOut,
    ClickSignalOut,
)
from webyuz_backend.services.click_quality import Counts, click_quality_report

router = APIRouter(tags=["click-quality"])


def _counts(c: Counts) -> ClickCountsOut:
    return ClickCountsOut(clicks=c.clicks, invalid_clicks=c.invalid_clicks, rate=c.rate)


@router.get("/reports/click-quality", response_model=ClickQualityOut)
def click_quality(
    session: SessionDep, account_id: str, date_from: date, date_to: date
) -> ClickQualityOut:
    r = click_quality_report(session, account_id, date_from, date_to)
    status = cast(Literal["ok", "unavailable"] | None, r.stream_status)
    return ClickQualityOut(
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
        stream_status=status,
        stream_error=r.stream_error,
        totals=_counts(r.totals),
        previous_totals=_counts(r.previous_totals),
        days=[ClickDayOut(date=d.date, **_counts(d.counts).model_dump()) for d in r.days],
        campaigns=[
            ClickCampaignOut(
                campaign_id=c.campaign_id,
                name=c.campaign.name if c.campaign else None,
                status=c.campaign.status if c.campaign else None,
                channel_type=c.campaign.channel_type if c.campaign else None,
                ip_exclusion=cast(Literal["campaign", "account", "unknown"], c.ip_exclusion),
                **_counts(c.counts).model_dump(),
            )
            for c in r.campaigns
        ],
        signals=[
            ClickSignalOut(
                code=s.code,
                severity=cast(Literal["info", "medium", "high"], s.severity),
                campaign_id=s.campaign_id,
                date=s.date,
                values=dict(s.values),
            )
            for s in r.signals
        ],
    )
