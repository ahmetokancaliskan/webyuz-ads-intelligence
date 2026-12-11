"""Write access to Google Ads (Phase 5), kept apart from the read-only gateway.

Only three kinds of change exist, all reversible and all at the lowest level of
risk the product allows (ADR-022):

* set a keyword's status (``ENABLED`` <-> ``PAUSED``) — AdGroupCriterionService
* add a campaign-level negative keyword — CampaignCriterionService (create)
* remove such a negative keyword (undo of the above) — CampaignCriterionService (remove)

Budgets, bidding strategies, conversion goals, targeting, ads and campaign
status are deliberately not reachable from here. Every mutate request is sent
once with ``validate_only=True`` before it is sent for real (services/changes.py).
Each call counts as one operation toward the daily API budget.

Field names: google-ads v26 protos (``MutateAdGroupCriteriaRequest``:
customer_id, operations, partial_failure, validate_only, response_content_type;
``AdGroupCriterionOperation``: update_mask, update; ``CampaignCriterionOperation``:
create, remove). See API_CAPABILITY_MATRIX.md.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Literal, Protocol

from webyuz_backend.integrations.google_ads.client import GoogleAdsGateway, _enum_name
from webyuz_backend.integrations.google_ads.gateway import AdsCredentials, AdsError

KeywordStatus = Literal["ENABLED", "PAUSED"]
NegativeMatch = Literal["EXACT", "PHRASE"]


@dataclass(frozen=True, slots=True)
class KeywordState:
    status: str  # ENABLED / PAUSED / REMOVED / ...
    text: str
    match_type: str | None


@dataclass(frozen=True, slots=True)
class NegativeKeyword:
    resource_name: str
    text: str
    match_type: str | None


class AdsMutator(Protocol):
    @property
    def operations_used(self) -> int: ...

    def keyword_state(
        self, customer_id: str, login: str | None, ad_group_id: str, criterion_id: str
    ) -> KeywordState | None: ...

    def campaign_status(
        self, customer_id: str, login: str | None, campaign_id: str
    ) -> str | None: ...

    def campaign_negatives(
        self, customer_id: str, login: str | None, campaign_id: str
    ) -> list[NegativeKeyword]: ...

    def set_keyword_status(
        self,
        customer_id: str,
        login: str | None,
        ad_group_id: str,
        criterion_id: str,
        status: KeywordStatus,
        *,
        validate_only: bool,
    ) -> str: ...

    def add_campaign_negative(
        self,
        customer_id: str,
        login: str | None,
        campaign_id: str,
        text: str,
        match_type: NegativeMatch,
        *,
        validate_only: bool,
    ) -> str: ...

    def remove_campaign_criterion(
        self, customer_id: str, login: str | None, resource_name: str, *, validate_only: bool
    ) -> str: ...


def _digits(value: str) -> str:
    if not value.isdigit():
        raise AdsError("invalid_id")
    return value


class GoogleAdsMutator:
    """google-ads implementation. Reads go through GAQL with numeric IDs only
    (validated), so no user text is ever placed in a query."""

    def __init__(self, creds: AdsCredentials) -> None:
        self._reader = GoogleAdsGateway(creds)

    @property
    def operations_used(self) -> int:
        return self._reader.operations_used

    def _client(self, login: str | None) -> Any:
        return self._reader._client(login)

    def keyword_state(
        self, customer_id: str, login: str | None, ad_group_id: str, criterion_id: str
    ) -> KeywordState | None:
        query = (
            "SELECT ad_group_criterion.status, ad_group_criterion.keyword.text, "  # noqa: S608
            "ad_group_criterion.keyword.match_type FROM ad_group_criterion "
            f"WHERE ad_group.id = {_digits(ad_group_id)} "  # nosec B608 (digits only)
            f"AND ad_group_criterion.criterion_id = {_digits(criterion_id)}"
        )
        for row in self._reader._search(customer_id, query, login):
            c = row.ad_group_criterion
            return KeywordState(
                _enum_name(c.status) or "UNKNOWN", c.keyword.text, _enum_name(c.keyword.match_type)
            )
        return None

    def campaign_status(self, customer_id: str, login: str | None, campaign_id: str) -> str | None:
        query = f"SELECT campaign.status FROM campaign WHERE campaign.id = {_digits(campaign_id)}"  # noqa: S608  # nosec B608
        for row in self._reader._search(customer_id, query, login):
            return _enum_name(row.campaign.status)
        return None

    def campaign_negatives(
        self, customer_id: str, login: str | None, campaign_id: str
    ) -> list[NegativeKeyword]:
        query = (
            "SELECT campaign_criterion.resource_name, campaign_criterion.keyword.text, "  # noqa: S608
            "campaign_criterion.keyword.match_type FROM campaign_criterion "
            f"WHERE campaign.id = {_digits(campaign_id)} "  # nosec B608 (digits only)
            "AND campaign_criterion.negative = TRUE AND campaign_criterion.type = KEYWORD"
        )
        return [
            NegativeKeyword(
                row.campaign_criterion.resource_name,
                row.campaign_criterion.keyword.text,
                _enum_name(row.campaign_criterion.keyword.match_type),
            )
            for row in self._reader._search(customer_id, query, login)
        ]

    def set_keyword_status(
        self,
        customer_id: str,
        login: str | None,
        ad_group_id: str,
        criterion_id: str,
        status: KeywordStatus,
        *,
        validate_only: bool,
    ) -> str:
        from google.api_core import protobuf_helpers

        client = self._client(login)
        service = client.get_service("AdGroupCriterionService")
        op = client.get_type("AdGroupCriterionOperation")
        op.update.resource_name = service.ad_group_criterion_path(
            customer_id, _digits(ad_group_id), _digits(criterion_id)
        )
        op.update.status = client.enums.AdGroupCriterionStatusEnum[status]
        client.copy_from(op.update_mask, protobuf_helpers.field_mask(None, op.update._pb))  # type: ignore[no-untyped-call]
        request = client.get_type("MutateAdGroupCriteriaRequest")
        request.customer_id = customer_id
        request.operations.append(op)
        request.validate_only = validate_only
        response = self._reader._call(service.mutate_ad_group_criteria, request=request)
        return str(response.results[0].resource_name) if response.results else ""

    def add_campaign_negative(
        self,
        customer_id: str,
        login: str | None,
        campaign_id: str,
        text: str,
        match_type: NegativeMatch,
        *,
        validate_only: bool,
    ) -> str:
        client = self._client(login)
        service = client.get_service("CampaignCriterionService")
        op = client.get_type("CampaignCriterionOperation")
        criterion = op.create
        criterion.campaign = client.get_service("CampaignService").campaign_path(
            customer_id, _digits(campaign_id)
        )
        criterion.negative = True
        criterion.keyword.text = text
        criterion.keyword.match_type = client.enums.KeywordMatchTypeEnum[match_type]
        request = client.get_type("MutateCampaignCriteriaRequest")
        request.customer_id = customer_id
        request.operations.append(op)
        request.validate_only = validate_only
        response = self._reader._call(service.mutate_campaign_criteria, request=request)
        return str(response.results[0].resource_name) if response.results else ""

    def remove_campaign_criterion(
        self, customer_id: str, login: str | None, resource_name: str, *, validate_only: bool
    ) -> str:
        if not resource_name.startswith(f"customers/{customer_id}/campaignCriteria/"):
            raise AdsError("invalid_resource_name")
        client = self._client(login)
        service = client.get_service("CampaignCriterionService")
        op = client.get_type("CampaignCriterionOperation")
        op.remove = resource_name
        request = client.get_type("MutateCampaignCriteriaRequest")
        request.customer_id = customer_id
        request.operations.append(op)
        request.validate_only = validate_only
        response = self._reader._call(service.mutate_campaign_criteria, request=request)
        return str(response.results[0].resource_name) if response.results else ""
