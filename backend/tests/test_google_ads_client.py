"""The google-ads backed gateway, with the RPC layer stubbed (real proto types)."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest
from google.ads.googleads.errors import GoogleAdsException
from google.ads.googleads.v26.common.types.ad_asset import AdTextAsset
from google.ads.googleads.v26.common.types.ad_type_infos import ResponsiveSearchAdInfo
from google.ads.googleads.v26.common.types.policy import PolicyTopicEntry
from google.ads.googleads.v26.enums.types.ad_type import AdTypeEnum
from google.ads.googleads.v26.enums.types.customer_status import CustomerStatusEnum
from google.ads.googleads.v26.enums.types.policy_approval_status import PolicyApprovalStatusEnum
from google.ads.googleads.v26.errors.types.authorization_error import AuthorizationErrorEnum
from google.ads.googleads.v26.errors.types.errors import ErrorCode, GoogleAdsError, GoogleAdsFailure
from google.ads.googleads.v26.errors.types.quota_error import QuotaErrorEnum
from google.ads.googleads.v26.resources.types.ad import Ad
from google.ads.googleads.v26.resources.types.ad_group_ad import AdGroupAd, AdGroupAdPolicySummary
from google.ads.googleads.v26.resources.types.conversion_action import ConversionAction
from google.ads.googleads.v26.resources.types.customer import Customer
from google.ads.googleads.v26.resources.types.customer_client import CustomerClient
from google.ads.googleads.v26.services.types.customer_service import (
    ListAccessibleCustomersResponse,
)
from google.ads.googleads.v26.services.types.google_ads_service import GoogleAdsRow
from google.auth.exceptions import RefreshError

from webyuz_backend.integrations.google_ads.client import (
    ADS_QUERY,
    CONVERSION_ACTIONS_QUERY,
    CUSTOMER_CLIENT_QUERY,
    CUSTOMER_QUERY,
    GoogleAdsGateway,
    classify_google_ads_exception,
)
from webyuz_backend.integrations.google_ads.gateway import AdsCredentials, AdsError
from webyuz_backend.integrations.google_ads.mutations import GoogleAdsMutator

CREDS = AdsCredentials("dev-token-xxxxxxxx", "id", "secret", "refresh")


def ads_exception(**code: Any) -> GoogleAdsException:
    failure = GoogleAdsFailure(errors=[GoogleAdsError(error_code=ErrorCode(**code))])
    return GoogleAdsException(None, None, failure, "req-1")


def test_classify_permission_denied() -> None:
    err = classify_google_ads_exception(
        ads_exception(
            authorization_error=AuthorizationErrorEnum.AuthorizationError.USER_PERMISSION_DENIED
        )
    )
    assert err.code == "authorization_error:USER_PERMISSION_DENIED"
    assert not err.retryable
    assert not err.needs_reauth


def test_classify_quota_is_retryable() -> None:
    err = classify_google_ads_exception(
        ads_exception(quota_error=QuotaErrorEnum.QuotaError.RESOURCE_EXHAUSTED)
    )
    assert err.retryable


def test_classify_unknown_shape() -> None:
    assert classify_google_ads_exception(object()).code == "google_ads_error"


class StubService:
    def __init__(self, behaviour: dict[str, Any]) -> None:
        self.behaviour = behaviour
        self.calls: list[tuple[str, dict[str, Any]]] = []

    def _run(self, name: str, **kwargs: Any) -> Any:
        self.calls.append((name, kwargs))
        result = self.behaviour[name]
        if isinstance(result, BaseException):
            raise result
        return result(**kwargs) if callable(result) else result

    def list_accessible_customers(self) -> Any:
        return self._run("list")

    def search(self, *, customer_id: str, query: str) -> Any:
        return self._run("search", customer_id=customer_id, query=query)


class StubClient:
    def __init__(self, service: StubService) -> None:
        self.service = service

    def get_service(self, _: str) -> StubService:
        return self.service


@pytest.fixture
def stub(monkeypatch: pytest.MonkeyPatch) -> tuple[GoogleAdsGateway, StubService, list[Any]]:
    service = StubService({})
    logins: list[Any] = []
    gw = GoogleAdsGateway(CREDS)

    def fake_client(login: str | None) -> StubClient:
        logins.append(login)
        return StubClient(service)

    monkeypatch.setattr(gw, "_client", fake_client)
    return gw, service, logins


def test_list_accessible(stub: tuple[GoogleAdsGateway, StubService, list[Any]]) -> None:
    gw, svc, _ = stub
    svc.behaviour["list"] = ListAccessibleCustomersResponse(
        resource_names=["customers/1234567890", "customers/9876543210"]
    )
    assert gw.list_accessible_customers() == ["1234567890", "9876543210"]
    assert gw.operations_used == 1


def test_get_customer(stub: tuple[GoogleAdsGateway, StubService, list[Any]]) -> None:
    gw, svc, logins = stub
    row = GoogleAdsRow(
        customer=Customer(
            id=1234567890,
            descriptive_name="Diş Kliniği",
            currency_code="TRY",
            time_zone="Europe/Istanbul",
            manager=False,
            test_account=True,
            status=CustomerStatusEnum.CustomerStatus.ENABLED,
        )
    )
    svc.behaviour["search"] = [row]
    info = gw.get_customer("1234567890")
    assert info.customer_id == "1234567890"
    assert info.descriptive_name == "Diş Kliniği"
    assert info.is_test_account is True
    assert info.status == "ENABLED"
    assert svc.calls[0][1]["query"] == CUSTOMER_QUERY
    assert logins == [None]


def test_list_customer_clients_uses_manager_as_login(
    stub: tuple[GoogleAdsGateway, StubService, list[Any]],
) -> None:
    gw, svc, logins = stub
    svc.behaviour["search"] = [
        GoogleAdsRow(customer_client=CustomerClient(id=1111111111, level=0, manager=True)),
        GoogleAdsRow(
            customer_client=CustomerClient(id=2222222222, level=1, hidden=True, currency_code="EUR")
        ),
    ]
    nodes = gw.list_customer_clients("1111111111")
    assert [n.customer.customer_id for n in nodes] == ["1111111111", "2222222222"]
    assert nodes[1].hidden is True
    assert nodes[1].customer.currency_code == "EUR"
    assert svc.calls[0][1] == {"customer_id": "1111111111", "query": CUSTOMER_CLIENT_QUERY}
    assert logins == ["1111111111"]


def test_errors_are_classified(stub: tuple[GoogleAdsGateway, StubService, list[Any]]) -> None:
    gw, svc, _ = stub
    svc.behaviour["search"] = ads_exception(
        authorization_error=AuthorizationErrorEnum.AuthorizationError.CUSTOMER_NOT_ENABLED
    )
    with pytest.raises(AdsError, match="CUSTOMER_NOT_ENABLED"):
        gw.get_customer("1234567890")
    svc.behaviour["list"] = RefreshError("invalid_grant")
    with pytest.raises(AdsError) as exc:
        gw.list_accessible_customers()
    assert exc.value.needs_reauth
    svc.behaviour["search"] = []
    with pytest.raises(AdsError, match="customer_not_found"):
        gw.get_customer("1234567890")


def test_real_client_construction_is_lazy_and_pinned() -> None:
    gw = GoogleAdsGateway(CREDS)
    client = gw._client("1111111111")
    assert client.login_customer_id == "1111111111"
    assert client.version == "v26"
    assert client.use_proto_plus is True
    assert gw._client("1111111111") is client
    assert "dev-token" not in repr(CREDS)


def test_list_ads_maps_rsa_text_and_policy(
    stub: tuple[GoogleAdsGateway, StubService, list[Any]],
) -> None:
    gw, svc, _ = stub
    ad = Ad(
        id=9001,
        type_=AdTypeEnum.AdType.RESPONSIVE_SEARCH_AD,
        final_urls=["https://example.com/implant"],
        responsive_search_ad=ResponsiveSearchAdInfo(
            headlines=[AdTextAsset(text="Diş İmplantı"), AdTextAsset(text="Ücretsiz Muayene")],
            descriptions=[AdTextAsset(text="Uzman kadro.")],
            path1="implant",
        ),
    )
    policy = AdGroupAdPolicySummary(
        approval_status=PolicyApprovalStatusEnum.PolicyApprovalStatus.APPROVED_LIMITED,
        policy_topic_entries=[PolicyTopicEntry(topic="TRADEMARKS_IN_AD_TEXT")],
    )
    svc.behaviour["search"] = [GoogleAdsRow(ad_group_ad=AdGroupAd(ad=ad, policy_summary=policy))]
    [row] = gw.list_ads("1234567890", None)
    assert svc.calls[0][1]["query"] == ADS_QUERY
    assert row.ad_id == "9001"
    assert row.type == "RESPONSIVE_SEARCH_AD"
    assert row.headlines == ("Diş İmplantı", "Ücretsiz Muayene")
    assert row.path1 == "implant"
    assert row.path2 is None
    assert row.approval_status == "APPROVED_LIMITED"
    assert row.policy_topics == ("TRADEMARKS_IN_AD_TEXT",)


def test_conversion_actions_distinguish_unset_from_false(
    stub: tuple[GoogleAdsGateway, StubService, list[Any]],
) -> None:
    gw, svc, _ = stub
    set_false = ConversionAction(id=7, name="Telefon", primary_for_goal=False)
    set_false.value_settings.default_value = 250.0
    set_false.value_settings.default_currency_code = "TRY"
    unset = ConversionAction(id=8, name="Form")
    svc.behaviour["search"] = [
        GoogleAdsRow(conversion_action=set_false),
        GoogleAdsRow(conversion_action=unset),
    ]
    a, b = gw.list_conversion_actions("1234567890", None)
    assert svc.calls[0][1]["query"] == CONVERSION_ACTIONS_QUERY
    assert a.primary_for_goal is False
    assert a.default_value == 250.0
    assert a.default_currency_code == "TRY"
    assert b.primary_for_goal is None
    assert b.default_value is None
    assert b.default_currency_code is None


# ---- write access (Phase 5): real request types, RPC stubbed --------------------


class _RecordingService:
    def __init__(self, real: Any, sent: list[Any]) -> None:
        self._real = real
        self._sent = sent

    def __getattr__(self, name: str) -> Any:
        if name.startswith("mutate_"):

            def send(*, request: Any) -> Any:
                self._sent.append(request)
                return SimpleNamespace(results=[SimpleNamespace(resource_name="rn/1")])

            return send
        return getattr(self._real, name)


class _RecordingClient:
    def __init__(self, real: Any, sent: list[Any]) -> None:
        self._real = real
        self._sent = sent

    def get_service(self, name: str) -> Any:
        return _RecordingService(self._real.get_service(name), self._sent)

    def __getattr__(self, name: str) -> Any:
        return getattr(self._real, name)


@pytest.fixture
def mutator(monkeypatch: pytest.MonkeyPatch) -> tuple[GoogleAdsMutator, list[Any]]:
    m = GoogleAdsMutator(CREDS)
    sent: list[Any] = []
    real = m._client
    monkeypatch.setattr(m, "_client", lambda login: _RecordingClient(real(login), sent))
    return m, sent


def test_keyword_status_request_is_a_masked_update(
    mutator: tuple[GoogleAdsMutator, list[Any]],
) -> None:
    m, sent = mutator
    assert m.set_keyword_status("1234567890", None, "101", "5001", "PAUSED", validate_only=True)
    req = sent[0]
    assert req.customer_id == "1234567890"
    assert req.validate_only is True
    op = req.operations[0]
    assert op.update.resource_name == "customers/1234567890/adGroupCriteria/101~5001"
    assert op.update.status.name == "PAUSED"
    assert sorted(op.update_mask.paths) == ["resource_name", "status"]
    assert m.operations_used == 1


def test_negative_keyword_request_creates_a_negative_criterion(
    mutator: tuple[GoogleAdsMutator, list[Any]],
) -> None:
    m, sent = mutator
    m.add_campaign_negative(
        "1234567890", "1111111111", "11", "iş ilanı", "EXACT", validate_only=False
    )
    req = sent[0]
    assert req.validate_only is False
    c = req.operations[0].create
    assert c.campaign == "customers/1234567890/campaigns/11"
    assert c.negative is True
    assert c.keyword.text == "iş ilanı"
    assert c.keyword.match_type.name == "EXACT"


def test_remove_only_accepts_this_customers_campaign_criteria(
    mutator: tuple[GoogleAdsMutator, list[Any]],
) -> None:
    m, sent = mutator
    rn = "customers/1234567890/campaignCriteria/11~901"
    m.remove_campaign_criterion("1234567890", None, rn, validate_only=True)
    assert sent[0].operations[0].remove == rn
    for bad in (
        "customers/9999999999/campaignCriteria/11~901",
        "customers/1234567890/campaigns/11",
    ):
        with pytest.raises(AdsError, match="invalid_resource_name"):
            m.remove_campaign_criterion("1234567890", None, bad, validate_only=True)
    with pytest.raises(AdsError, match="invalid_id"):
        m.campaign_status("1234567890", None, "11 OR 1=1")
