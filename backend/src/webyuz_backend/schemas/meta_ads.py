from __future__ import annotations

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class MetaStatusOut(BaseModel):
    token_configured: bool
    secure_store_available: bool
    api_version: str
    accounts: int
    visible_accounts: int


class MetaIdentityOut(BaseModel):
    id: str
    name: str | None


class MetaAccountOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    account_id: str
    name: str | None
    currency_code: str | None
    time_zone: str | None
    account_status: int | None
    disable_reason: int | None
    business_name: str | None
    client_id: str | None
    visible: bool
    last_seen_at: datetime | None
    last_synced_at: datetime | None
    last_sync_status: str | None
    last_sync_error: str | None
    synced_from: date | None
    synced_to: date | None


class MetaAccountPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    client_id: str | None = Field(default=None, max_length=36)


class MetaSyncIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    days: Literal[7, 30, 90] = 30


class MetaTotalsOut(BaseModel):
    impressions: int
    clicks: int
    spend_micros: int
    ctr: float | None
    cpc_micros: int | None
    cpm_micros: int | None


class MetaDayOut(MetaTotalsOut):
    date: date


class MetaCampaignOut(MetaTotalsOut):
    campaign_id: str
    name: str | None
    status: str | None
    effective_status: str | None
    objective: str | None
    daily_budget_micros: int | None
    lifetime_budget_micros: int | None


class MetaSignalOut(BaseModel):
    code: str
    severity: Literal["high", "medium", "info"]
    campaign_id: str | None
    values: dict[str, float | int | str | None]


class MetaReportOut(BaseModel):
    account: MetaAccountOut
    date_from: date
    date_to: date
    coverage_complete: bool
    totals: MetaTotalsOut
    days: list[MetaDayOut]
    campaigns: list[MetaCampaignOut]
    signals: list[MetaSignalOut]
