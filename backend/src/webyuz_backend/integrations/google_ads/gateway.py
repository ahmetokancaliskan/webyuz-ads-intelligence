"""Read-only gateway interface. The real implementation wraps google-ads;
tests use a fake. Nothing here can mutate an Ads account."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Protocol


@dataclass(frozen=True, slots=True)
class AdsCredentials:
    developer_token: str
    client_id: str
    client_secret: str
    refresh_token: str

    def __repr__(self) -> str:
        return "AdsCredentials(<redacted>)"


@dataclass(frozen=True, slots=True)
class CustomerInfo:
    customer_id: str  # 10 digits, no dashes
    descriptive_name: str | None
    currency_code: str | None
    time_zone: str | None
    is_manager: bool
    is_test_account: bool
    status: str | None


@dataclass(frozen=True, slots=True)
class ClientNode:
    customer: CustomerInfo
    level: int  # 0 = the manager itself
    hidden: bool = False


@dataclass(frozen=True, slots=True)
class CampaignRow:
    campaign_id: str
    name: str
    status: str
    primary_status: str | None
    channel_type: str | None
    bidding_strategy_type: str | None
    budget_amount_micros: int | None
    start_date_time: str | None
    end_date_time: str | None


@dataclass(frozen=True, slots=True)
class CampaignDayRow:
    campaign_id: str
    date: date
    impressions: int
    clicks: int
    cost_micros: int
    conversions: float
    conversions_value: float  # account currency units, as the API returns it
    all_conversions: float


@dataclass(frozen=True, slots=True)
class MetricValues:
    impressions: int
    clicks: int
    cost_micros: int
    conversions: float
    conversions_value: float  # account currency units, as the API returns it


@dataclass(frozen=True, slots=True)
class AdGroupRow:
    ad_group_id: str
    campaign_id: str
    name: str
    status: str


@dataclass(frozen=True, slots=True)
class KeywordRow:
    ad_group_id: str
    criterion_id: str
    campaign_id: str
    text: str
    match_type: str | None
    status: str
    quality_score: int | None  # None when Google has too little data


@dataclass(frozen=True, slots=True)
class KeywordDayRow:
    ad_group_id: str
    criterion_id: str
    date: date
    metrics: MetricValues


@dataclass(frozen=True, slots=True)
class SearchTermDayRow:
    campaign_id: str
    ad_group_id: str
    search_term: str
    status: str | None  # ADDED / EXCLUDED / ADDED_EXCLUDED / NONE
    date: date
    metrics: MetricValues


@dataclass(frozen=True, slots=True)
class AdRow:
    ad_group_id: str
    ad_id: str
    campaign_id: str
    type: str | None
    status: str
    ad_strength: str | None
    approval_status: str | None
    review_status: str | None
    policy_topics: tuple[str, ...]
    final_urls: tuple[str, ...]
    # Responsive search ads only; empty for other ad types.
    headlines: tuple[str, ...]
    descriptions: tuple[str, ...]
    path1: str | None
    path2: str | None


@dataclass(frozen=True, slots=True)
class AdDayRow:
    ad_group_id: str
    ad_id: str
    date: date
    metrics: MetricValues


@dataclass(frozen=True, slots=True)
class ConversionActionRow:
    conversion_action_id: str
    name: str
    status: str
    type: str | None
    category: str | None
    origin: str | None
    primary_for_goal: bool | None
    include_in_conversions_metric: bool | None
    counting_type: str | None
    default_value: float | None  # in default_currency_code units, as the API returns it
    default_currency_code: str | None
    always_use_default_value: bool | None
    click_through_lookback_days: int | None
    view_through_lookback_days: int | None


class AdsError(Exception):
    """Classified Google Ads / transport failure. ``code`` is safe to store and show."""

    def __init__(self, code: str, *, retryable: bool = False, needs_reauth: bool = False) -> None:
        super().__init__(code)
        self.code = code
        self.retryable = retryable
        self.needs_reauth = needs_reauth


class AdsGateway(Protocol):
    @property
    def operations_used(self) -> int: ...

    def list_accessible_customers(self) -> list[str]: ...

    def get_customer(self, customer_id: str) -> CustomerInfo: ...

    def list_customer_clients(self, manager_id: str) -> list[ClientNode]: ...

    def list_campaigns(
        self, customer_id: str, login_customer_id: str | None
    ) -> list[CampaignRow]: ...

    def campaign_daily_metrics(
        self, customer_id: str, login_customer_id: str | None, date_from: date, date_to: date
    ) -> list[CampaignDayRow]: ...

    def list_ad_groups(
        self, customer_id: str, login_customer_id: str | None
    ) -> list[AdGroupRow]: ...

    def list_keywords(
        self, customer_id: str, login_customer_id: str | None
    ) -> list[KeywordRow]: ...

    def keyword_daily_metrics(
        self, customer_id: str, login_customer_id: str | None, date_from: date, date_to: date
    ) -> list[KeywordDayRow]: ...

    def search_term_daily_metrics(
        self, customer_id: str, login_customer_id: str | None, date_from: date, date_to: date
    ) -> list[SearchTermDayRow]: ...

    def list_ads(self, customer_id: str, login_customer_id: str | None) -> list[AdRow]: ...

    def ad_daily_metrics(
        self, customer_id: str, login_customer_id: str | None, date_from: date, date_to: date
    ) -> list[AdDayRow]: ...

    def list_conversion_actions(
        self, customer_id: str, login_customer_id: str | None
    ) -> list[ConversionActionRow]: ...


def normalize_customer_id(value: str) -> str:
    digits = value.rsplit("/", 1)[-1].replace("-", "").strip()
    if digits.isdigit() and len(digits) < 10:
        digits = digits.zfill(10)
    if not (digits.isdigit() and len(digits) == 10):
        raise ValueError("invalid customer id")
    return digits
