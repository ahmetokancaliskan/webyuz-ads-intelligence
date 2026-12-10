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


def normalize_customer_id(value: str) -> str:
    digits = value.rsplit("/", 1)[-1].replace("-", "").strip()
    if digits.isdigit() and len(digits) < 10:
        digits = digits.zfill(10)
    if not (digits.isdigit() and len(digits) == 10):
        raise ValueError("invalid customer id")
    return digits
