from __future__ import annotations

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field

from webyuz_backend.schemas.common import ApiModel, OutModel


class SyncRequest(ApiModel):
    # None = every non-manager account with an access path.
    account_ids: list[str] | None = Field(default=None, max_length=1000)


class SyncEnqueueOut(BaseModel):
    queued: int
    job_ids: list[str]
    skipped_open: int
    skipped_no_access: int


class SyncJobOut(OutModel):
    id: str
    kind: Literal["account_sync", "discovery", "diagnostic"]
    ads_account_id: str | None
    status: Literal["queued", "running", "succeeded", "failed"]
    date_from: date | None
    date_to: date | None
    queued_at: datetime
    started_at: datetime | None
    finished_at: datetime | None
    attempts: int
    operations_used: int
    rows_written: int
    error_code: str | None


class SyncUsageOut(BaseModel):
    operations_used_24h: int
    daily_budget: int


class MetricsOut(BaseModel):
    impressions: int
    clicks: int
    cost_micros: int
    conversions: float
    conversions_value_micros: int
    all_conversions: float
    ctr: float | None
    average_cpc_micros: int | None
    conversion_rate: float | None
    cost_per_conversion_micros: int | None
    roas: float | None


class CampaignRowOut(BaseModel):
    campaign_id: str
    name: str | None
    status: str | None
    primary_status: str | None
    channel_type: str | None
    bidding_strategy_type: str | None
    budget_amount_micros: int | None
    metrics: MetricsOut


class CampaignReportOut(BaseModel):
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
    totals: MetricsOut
    previous_totals: MetricsOut
    campaigns: list[CampaignRowOut]


class CoverageOut(BaseModel):
    account_id: str
    customer_id: str
    account_name: str | None
    currency_code: str | None
    time_zone: str | None
    date_from: date
    date_to: date
    synced_from: date | None
    synced_to: date | None
    coverage_complete: bool
    last_synced_at: datetime | None


class KeywordRowOut(BaseModel):
    ad_group_id: str
    criterion_id: str
    text: str | None
    match_type: str | None
    status: str | None
    quality_score: int | None
    campaign_name: str | None
    ad_group_name: str | None
    metrics: MetricsOut


class KeywordReportOut(CoverageOut):
    keywords: list[KeywordRowOut]


class SearchTermRowOut(BaseModel):
    search_term: str
    campaign_id: str
    ad_group_id: str
    campaign_name: str | None
    ad_group_name: str | None
    status: str | None
    metrics: MetricsOut


class SearchTermReportOut(CoverageOut):
    total: int
    search_terms: list[SearchTermRowOut]


class AdRowOut(BaseModel):
    ad_group_id: str
    ad_id: str
    type: str | None
    status: str | None
    ad_strength: str | None
    approval_status: str | None
    review_status: str | None
    policy_topics: list[str]
    final_urls: list[str]
    headlines: list[str]
    descriptions: list[str]
    path1: str | None
    path2: str | None
    campaign_name: str | None
    ad_group_name: str | None
    metrics: MetricsOut


class AdReportOut(CoverageOut):
    ads: list[AdRowOut]


class ConversionActionOut(OutModel):
    conversion_action_id: str
    name: str
    status: str
    type: str | None
    category: str | None
    origin: str | None
    primary_for_goal: bool | None
    include_in_conversions_metric: bool | None
    counting_type: str | None
    default_value_micros: int | None
    default_currency_code: str | None
    always_use_default_value: bool | None
    click_through_lookback_days: int | None
    view_through_lookback_days: int | None


class ConversionActionsOut(BaseModel):
    account_id: str
    customer_id: str
    account_name: str | None
    last_synced_at: datetime | None
    conversion_actions: list[ConversionActionOut]


class AccountSummaryOut(BaseModel):
    account_id: str
    customer_id: str
    account_name: str | None
    currency_code: str | None
    time_zone: str | None
    last_synced_at: datetime | None
    synced_from: date | None
    synced_to: date | None
    coverage_complete: bool
    totals: MetricsOut
    previous_totals: MetricsOut


class CurrencyTotalsOut(BaseModel):
    currency_code: str | None
    accounts: int
    incomplete_accounts: int
    totals: MetricsOut
    previous_totals: MetricsOut


class AccountsOverviewOut(BaseModel):
    date_from: date
    date_to: date
    previous_from: date
    previous_to: date
    accounts: list[AccountSummaryOut]
    currencies: list[CurrencyTotalsOut]


class NotificationOut(BaseModel):
    key: str
    kind: str
    severity: Literal["info", "warning", "danger"]
    params: dict[str, str | int]
    entity_type: str | None
    entity_id: str | None
    since: datetime | None
    read: bool


class NotificationsOut(BaseModel):
    unread: int
    items: list[NotificationOut]


class MarkReadRequest(ApiModel):
    keys: list[str] | None = Field(default=None, max_length=500)


class LimitedCampaignOut(BaseModel):
    campaign_id: str
    name: str
    budget_micros: int | None
    impression_share: float
    budget_lost: float | None


class AccountBudgetOut(BaseModel):
    account_id: str
    customer_id: str
    account_name: str | None
    client_name: str | None
    currency_code: str | None
    today: date
    days_in_month: int
    elapsed_days: int
    month_covered: bool
    mtd_cost_micros: int
    projected_micros: int | None
    daily_budget_micros: int
    monthly_budget_micros: int | None
    budget_currency_mismatch: bool
    pacing: float | None
    limited_campaigns: list[LimitedCampaignOut]


class BudgetOverviewOut(BaseModel):
    accounts: list[AccountBudgetOut]
