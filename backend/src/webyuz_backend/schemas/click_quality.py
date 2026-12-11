from __future__ import annotations

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel


class ClickCountsOut(BaseModel):
    clicks: int
    invalid_clicks: int
    rate: float | None


class ClickDayOut(ClickCountsOut):
    date: date


class ClickCampaignOut(ClickCountsOut):
    campaign_id: str
    name: str | None
    status: str | None
    channel_type: str | None
    ip_exclusion: Literal["campaign", "account", "unknown"]


class ClickSignalOut(BaseModel):
    code: str
    severity: Literal["info", "medium", "high"]
    campaign_id: str | None
    date: date | None
    values: dict[str, float | int | str | bool | None]


class ClickQualityOut(BaseModel):
    account_id: str
    customer_id: str
    account_name: str | None
    currency_code: str | None
    time_zone: str | None
    date_from: date
    date_to: date
    previous_from: date
    previous_to: date
    synced_from: date | None
    synced_to: date | None
    coverage_complete: bool
    last_synced_at: datetime | None
    stream_status: Literal["ok", "unavailable"] | None
    stream_error: str | None
    totals: ClickCountsOut
    previous_totals: ClickCountsOut
    days: list[ClickDayOut]
    campaigns: list[ClickCampaignOut]
    signals: list[ClickSignalOut]
