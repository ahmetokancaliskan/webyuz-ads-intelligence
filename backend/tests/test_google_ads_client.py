"""The google-ads backed gateway, with the RPC layer stubbed (real proto types)."""

from __future__ import annotations

from typing import Any

import pytest
from google.ads.googleads.errors import GoogleAdsException
from google.ads.googleads.v26.enums.types.customer_status import CustomerStatusEnum
from google.ads.googleads.v26.errors.types.authorization_error import AuthorizationErrorEnum
from google.ads.googleads.v26.errors.types.errors import ErrorCode, GoogleAdsError, GoogleAdsFailure
from google.ads.googleads.v26.errors.types.quota_error import QuotaErrorEnum
from google.ads.googleads.v26.resources.types.customer import Customer
from google.ads.googleads.v26.resources.types.customer_client import CustomerClient
from google.ads.googleads.v26.services.types.customer_service import (
    ListAccessibleCustomersResponse,
)
from google.ads.googleads.v26.services.types.google_ads_service import GoogleAdsRow
from google.auth.exceptions import RefreshError

from webyuz_backend.integrations.google_ads.client import (
    CUSTOMER_CLIENT_QUERY,
    CUSTOMER_QUERY,
    GoogleAdsGateway,
    classify_google_ads_exception,
)
from webyuz_backend.integrations.google_ads.gateway import AdsCredentials, AdsError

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
