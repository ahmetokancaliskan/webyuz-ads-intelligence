"""Read-only Meta Marketing API surface used by the app (ADR-030).

Every field here is listed in ``API_CAPABILITY_MATRIX.md`` with its official
source. Nothing in this module can create, change or delete an ad object.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Protocol


class MetaApiError(Exception):
    """A Meta API failure, reduced to a stable code. Never carries the token."""

    def __init__(self, code: str, *, retryable: bool = False) -> None:
        super().__init__(code)
        self.code = code
        self.retryable = retryable


@dataclass(frozen=True, slots=True)
class MetaIdentity:
    id: str
    name: str | None


@dataclass(frozen=True, slots=True)
class MetaAdAccountRow:
    id: str  # "act_<account_id>"
    account_id: str
    name: str | None
    currency: str | None
    timezone_name: str | None
    account_status: int | None
    disable_reason: int | None
    business_name: str | None


@dataclass(frozen=True, slots=True)
class MetaCampaignRow:
    id: str
    name: str | None
    status: str | None
    effective_status: str | None
    objective: str | None
    daily_budget: int | None  # account currency minimum denomination (e.g. cents)
    lifetime_budget: int | None


@dataclass(frozen=True, slots=True)
class MetaInsightRow:
    """One day of insights; ``campaign_id`` is None for account-level rows."""

    campaign_id: str | None
    date: date
    impressions: int
    clicks: int
    spend: str  # decimal string in the account currency's standard unit


class MetaGateway(Protocol):
    def me(self) -> MetaIdentity: ...

    def ad_accounts(self) -> list[MetaAdAccountRow]: ...

    def campaigns(self, account_id: str) -> list[MetaCampaignRow]: ...

    def daily_insights(
        self, account_id: str, level: str, since: date, until: date
    ) -> list[MetaInsightRow]: ...
