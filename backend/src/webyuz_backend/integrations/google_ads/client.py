"""google-ads backed implementation of :class:`AdsGateway` (read-only).

Only ``CustomerService.ListAccessibleCustomers`` and ``GoogleAdsService.Search``
are called. Every call counts as one operation toward the daily budget.
"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import date
from typing import Any

from webyuz_backend.integrations.google_ads import API_VERSION
from webyuz_backend.integrations.google_ads.gateway import (
    AdDayRow,
    AdGroupRow,
    AdRow,
    AdsCredentials,
    AdsError,
    CampaignDayRow,
    CampaignRow,
    ClientNode,
    ConversionActionRow,
    CustomerInfo,
    InvalidClickDayRow,
    KeywordDayRow,
    KeywordRow,
    LocationDayRow,
    MetricValues,
    SearchTermDayRow,
    SegmentDayRow,
    normalize_customer_id,
)
from webyuz_backend.security.redaction import redact_text

TOKEN_URI = "https://oauth2.googleapis.com/token"  # noqa: S105  # nosec B105 (URL)

CUSTOMER_QUERY = (
    "SELECT customer.id, customer.descriptive_name, customer.currency_code, "
    "customer.time_zone, customer.manager, customer.test_account, customer.status "
    "FROM customer LIMIT 1"
)
CUSTOMER_CLIENT_QUERY = (
    "SELECT customer_client.id, customer_client.descriptive_name, "
    "customer_client.currency_code, customer_client.time_zone, customer_client.manager, "
    "customer_client.test_account, customer_client.status, customer_client.level, "
    "customer_client.hidden FROM customer_client"
)

CAMPAIGNS_QUERY = (
    "SELECT campaign.id, campaign.name, campaign.status, campaign.primary_status, "
    "campaign.advertising_channel_type, campaign.bidding_strategy_type, "
    "campaign.start_date_time, campaign.end_date_time, campaign_budget.amount_micros, "
    "campaign.network_settings.target_google_search, "
    "campaign.network_settings.target_search_network, "
    "campaign.network_settings.target_content_network, "
    "campaign.geo_target_type_setting.positive_geo_target_type, "
    "customer.auto_tagging_enabled "
    "FROM campaign"
)


CAMPAIGN_METRICS_SELECT = (
    "SELECT campaign.id, segments.date, metrics.impressions, metrics.clicks, "
    "metrics.cost_micros, metrics.conversions, metrics.conversions_value, "
    "metrics.all_conversions, metrics.search_impression_share, "
    "metrics.search_budget_lost_impression_share, metrics.search_rank_lost_impression_share "
    "FROM campaign"
)
# Summed to account level by the sync; FROM campaign because hour/device are
# documented segments of the campaign resource.
SEGMENT_METRICS_SELECT = (
    "SELECT segments.date, segments.hour, segments.device, "
    "metrics.impressions, metrics.clicks, metrics.cost_micros, "
    "metrics.conversions, metrics.conversions_value FROM campaign"
)
# Read separately from the main campaign query: if Google rejects the field
# combination for an account, only the click-quality stream is lost (ADR-028).
INVALID_CLICKS_SELECT = (
    "SELECT campaign.id, segments.date, metrics.clicks, metrics.invalid_clicks FROM campaign"
)
USER_LOCATION_SELECT = (
    "SELECT user_location_view.country_criterion_id, user_location_view.targeting_location, "
    "segments.date, "
    "metrics.impressions, metrics.clicks, metrics.cost_micros, "
    "metrics.conversions, metrics.conversions_value FROM user_location_view"
)
GEOGRAPHIC_SELECT = (
    "SELECT geographic_view.country_criterion_id, geographic_view.location_type, "
    "segments.date, "
    "metrics.impressions, metrics.clicks, metrics.cost_micros, "
    "metrics.conversions, metrics.conversions_value FROM geographic_view"
)


AD_GROUPS_QUERY = (
    "SELECT ad_group.id, ad_group.name, ad_group.status, campaign.id "
    "FROM ad_group WHERE ad_group.status != 'REMOVED'"
)
KEYWORDS_QUERY = (
    "SELECT campaign.id, ad_group.id, ad_group_criterion.criterion_id, "
    "ad_group_criterion.keyword.text, ad_group_criterion.keyword.match_type, "
    "ad_group_criterion.status, ad_group_criterion.quality_info.quality_score "
    "FROM ad_group_criterion WHERE ad_group_criterion.type = 'KEYWORD' "
    "AND ad_group_criterion.negative = FALSE AND ad_group_criterion.status != 'REMOVED'"
)
KEYWORD_METRICS_SELECT = (
    "SELECT ad_group.id, ad_group_criterion.criterion_id, segments.date, "
    "metrics.impressions, metrics.clicks, metrics.cost_micros, "
    "metrics.conversions, metrics.conversions_value FROM keyword_view"
)
SEARCH_TERM_METRICS_SELECT = (
    "SELECT campaign.id, ad_group.id, search_term_view.search_term, "
    "search_term_view.status, segments.date, "
    "metrics.impressions, metrics.clicks, metrics.cost_micros, "
    "metrics.conversions, metrics.conversions_value FROM search_term_view"
)

ADS_QUERY = (
    "SELECT campaign.id, ad_group.id, ad_group_ad.ad.id, ad_group_ad.ad.type, "
    "ad_group_ad.status, ad_group_ad.ad_strength, "
    "ad_group_ad.policy_summary.approval_status, ad_group_ad.policy_summary.review_status, "
    "ad_group_ad.policy_summary.policy_topic_entries, ad_group_ad.ad.final_urls, "
    "ad_group_ad.ad.responsive_search_ad.headlines, "
    "ad_group_ad.ad.responsive_search_ad.descriptions, "
    "ad_group_ad.ad.responsive_search_ad.path1, ad_group_ad.ad.responsive_search_ad.path2 "
    "FROM ad_group_ad WHERE ad_group_ad.status != 'REMOVED'"
)
AD_METRICS_SELECT = (
    "SELECT ad_group.id, ad_group_ad.ad.id, segments.date, "
    "metrics.impressions, metrics.clicks, metrics.cost_micros, "
    "metrics.conversions, metrics.conversions_value FROM ad_group_ad"
)
CONVERSION_ACTIONS_QUERY = (
    "SELECT conversion_action.id, conversion_action.name, conversion_action.status, "
    "conversion_action.type, conversion_action.category, conversion_action.origin, "
    "conversion_action.primary_for_goal, conversion_action.include_in_conversions_metric, "
    "conversion_action.counting_type, conversion_action.value_settings.default_value, "
    "conversion_action.value_settings.default_currency_code, "
    "conversion_action.value_settings.always_use_default_value, "
    "conversion_action.click_through_lookback_window_days, "
    "conversion_action.view_through_lookback_window_days "
    "FROM conversion_action WHERE conversion_action.status != 'REMOVED'"
)


def _between(date_from: date, date_to: date) -> str:
    # Dates come from date objects (isoformat), never from user text.
    return f" WHERE segments.date BETWEEN '{date_from.isoformat()}' AND '{date_to.isoformat()}'"


def _metric_values(m: Any) -> MetricValues:
    return MetricValues(
        impressions=int(m.impressions),
        clicks=int(m.clicks),
        cost_micros=int(m.cost_micros),
        conversions=float(m.conversions),
        conversions_value=float(m.conversions_value),
    )


def campaign_metrics_query(date_from: date, date_to: date) -> str:
    # Dates come from date objects (isoformat), never from user text.
    return CAMPAIGN_METRICS_SELECT + _between(date_from, date_to)


def _opt(message: Any, field: str) -> Any:
    """Value of an optional proto field, or None when it was not set (proto-plus ``in``)."""
    return getattr(message, field) if field in message else None


def _enum_name(value: Any) -> str | None:
    name = getattr(value, "name", None)
    return str(name) if name else None


_RETRYABLE = {
    "quota_error:RESOURCE_EXHAUSTED",
    "quota_error:RESOURCE_TEMPORARILY_EXHAUSTED",
    "internal_error:INTERNAL_ERROR",
    "internal_error:TRANSIENT_ERROR",
    "internal_error:DEADLINE_EXCEEDED",
}


def classify_google_ads_exception(exc: Any) -> AdsError:
    """Map GoogleAdsException to a code like ``authorization_error:USER_PERMISSION_DENIED``."""
    code = "google_ads_error"
    detail: str | None = None
    try:
        error = exc.failure.errors[0]
        field = type(error.error_code).pb(error.error_code).WhichOneof("error_code")
        value = getattr(error.error_code, field)
        code = f"{field}:{getattr(value, 'name', value)}"
        detail = redact_text(str(getattr(error, "message", "") or ""))[:300] or None
    except (AttributeError, IndexError, TypeError):
        pass
    needs_reauth = code.startswith("authentication_error:")
    return AdsError(code, retryable=code in _RETRYABLE, needs_reauth=needs_reauth, detail=detail)


class GoogleAdsGateway:
    def __init__(self, creds: AdsCredentials) -> None:
        self._creds = creds
        self._ops = 0
        self._clients: dict[str | None, Any] = {}

    @property
    def operations_used(self) -> int:
        return self._ops

    def _client(self, login_customer_id: str | None) -> Any:
        if login_customer_id not in self._clients:
            from google.ads.googleads.client import GoogleAdsClient
            from google.oauth2.credentials import Credentials

            credentials = Credentials(  # type: ignore[no-untyped-call]
                token=None,
                refresh_token=self._creds.refresh_token,
                client_id=self._creds.client_id,
                client_secret=self._creds.client_secret,
                token_uri=TOKEN_URI,
            )
            self._clients[login_customer_id] = GoogleAdsClient(
                credentials=credentials,
                developer_token=self._creds.developer_token,
                login_customer_id=login_customer_id,
                use_proto_plus=True,
                version=API_VERSION,
            )
        return self._clients[login_customer_id]

    def _call(self, fn: Any, *args: Any, **kwargs: Any) -> Any:
        from google.ads.googleads.errors import GoogleAdsException
        from google.auth.exceptions import RefreshError, TransportError

        self._ops += 1
        try:
            return fn(*args, **kwargs)
        except GoogleAdsException as exc:
            raise classify_google_ads_exception(exc) from None
        except RefreshError:
            raise AdsError("oauth_refresh_failed", needs_reauth=True) from None
        except TransportError:
            raise AdsError("network_error", retryable=True) from None
        except Exception as exc:  # grpc errors without a GoogleAdsFailure
            raise AdsError(f"transport:{type(exc).__name__}", retryable=True) from None

    def list_campaigns(self, customer_id: str, login_customer_id: str | None) -> list[CampaignRow]:
        rows = self._search(customer_id, CAMPAIGNS_QUERY, login_customer_id)
        out: list[CampaignRow] = []
        for row in rows:
            c = row.campaign
            budget = row.campaign_budget.amount_micros if row.campaign_budget else None
            out.append(
                CampaignRow(
                    campaign_id=str(c.id),
                    name=c.name,
                    status=_enum_name(c.status) or "UNKNOWN",
                    primary_status=_enum_name(c.primary_status),
                    channel_type=_enum_name(c.advertising_channel_type),
                    bidding_strategy_type=_enum_name(c.bidding_strategy_type),
                    budget_amount_micros=int(budget) if budget else None,
                    start_date_time=c.start_date_time or None,
                    end_date_time=c.end_date_time or None,
                    target_google_search=_opt(c.network_settings, "target_google_search"),
                    target_search_network=_opt(c.network_settings, "target_search_network"),
                    target_content_network=_opt(c.network_settings, "target_content_network"),
                    positive_geo_target_type=_enum_name(
                        c.geo_target_type_setting.positive_geo_target_type
                    ),
                    auto_tagging_enabled=_opt(row.customer, "auto_tagging_enabled"),
                )
            )
        return out

    def campaign_daily_metrics(
        self, customer_id: str, login_customer_id: str | None, date_from: date, date_to: date
    ) -> list[CampaignDayRow]:
        rows = self._search(
            customer_id, campaign_metrics_query(date_from, date_to), login_customer_id
        )
        return [
            CampaignDayRow(
                campaign_id=str(row.campaign.id),
                date=date.fromisoformat(row.segments.date),
                impressions=int(row.metrics.impressions),
                clicks=int(row.metrics.clicks),
                cost_micros=int(row.metrics.cost_micros),
                conversions=float(row.metrics.conversions),
                conversions_value=float(row.metrics.conversions_value),
                all_conversions=float(row.metrics.all_conversions),
                search_impression_share=_opt(row.metrics, "search_impression_share"),
                search_budget_lost_impression_share=_opt(
                    row.metrics, "search_budget_lost_impression_share"
                ),
                search_rank_lost_impression_share=_opt(
                    row.metrics, "search_rank_lost_impression_share"
                ),
            )
            for row in rows
        ]

    def list_ad_groups(self, customer_id: str, login_customer_id: str | None) -> list[AdGroupRow]:
        return [
            AdGroupRow(
                ad_group_id=str(row.ad_group.id),
                campaign_id=str(row.campaign.id),
                name=row.ad_group.name,
                status=_enum_name(row.ad_group.status) or "UNKNOWN",
            )
            for row in self._search(customer_id, AD_GROUPS_QUERY, login_customer_id)
        ]

    def list_keywords(self, customer_id: str, login_customer_id: str | None) -> list[KeywordRow]:
        out: list[KeywordRow] = []
        for row in self._search(customer_id, KEYWORDS_QUERY, login_customer_id):
            c = row.ad_group_criterion
            qs = int(c.quality_info.quality_score) if c.quality_info.quality_score else None
            out.append(
                KeywordRow(
                    ad_group_id=str(row.ad_group.id),
                    criterion_id=str(c.criterion_id),
                    campaign_id=str(row.campaign.id),
                    text=c.keyword.text,
                    match_type=_enum_name(c.keyword.match_type),
                    status=_enum_name(c.status) or "UNKNOWN",
                    quality_score=qs,
                )
            )
        return out

    def keyword_daily_metrics(
        self, customer_id: str, login_customer_id: str | None, date_from: date, date_to: date
    ) -> list[KeywordDayRow]:
        query = KEYWORD_METRICS_SELECT + _between(date_from, date_to)
        return [
            KeywordDayRow(
                ad_group_id=str(row.ad_group.id),
                criterion_id=str(row.ad_group_criterion.criterion_id),
                date=date.fromisoformat(row.segments.date),
                metrics=_metric_values(row.metrics),
            )
            for row in self._search(customer_id, query, login_customer_id)
        ]

    def search_term_daily_metrics(
        self, customer_id: str, login_customer_id: str | None, date_from: date, date_to: date
    ) -> list[SearchTermDayRow]:
        query = SEARCH_TERM_METRICS_SELECT + _between(date_from, date_to)
        return [
            SearchTermDayRow(
                campaign_id=str(row.campaign.id),
                ad_group_id=str(row.ad_group.id),
                search_term=row.search_term_view.search_term,
                status=_enum_name(row.search_term_view.status),
                date=date.fromisoformat(row.segments.date),
                metrics=_metric_values(row.metrics),
            )
            for row in self._search(customer_id, query, login_customer_id)
        ]

    def list_ads(self, customer_id: str, login_customer_id: str | None) -> list[AdRow]:
        out: list[AdRow] = []
        for row in self._search(customer_id, ADS_QUERY, login_customer_id):
            aga = row.ad_group_ad
            ad, ps, rsa = aga.ad, aga.policy_summary, aga.ad.responsive_search_ad
            out.append(
                AdRow(
                    ad_group_id=str(row.ad_group.id),
                    ad_id=str(ad.id),
                    campaign_id=str(row.campaign.id),
                    type=_enum_name(ad.type_),
                    status=_enum_name(aga.status) or "UNKNOWN",
                    ad_strength=_enum_name(aga.ad_strength),
                    approval_status=_enum_name(ps.approval_status),
                    review_status=_enum_name(ps.review_status),
                    policy_topics=tuple(e.topic for e in ps.policy_topic_entries if e.topic),
                    final_urls=tuple(ad.final_urls),
                    headlines=tuple(h.text for h in rsa.headlines),
                    descriptions=tuple(d.text for d in rsa.descriptions),
                    path1=rsa.path1 or None,
                    path2=rsa.path2 or None,
                )
            )
        return out

    def ad_daily_metrics(
        self, customer_id: str, login_customer_id: str | None, date_from: date, date_to: date
    ) -> list[AdDayRow]:
        query = AD_METRICS_SELECT + _between(date_from, date_to)
        return [
            AdDayRow(
                ad_group_id=str(row.ad_group.id),
                ad_id=str(row.ad_group_ad.ad.id),
                date=date.fromisoformat(row.segments.date),
                metrics=_metric_values(row.metrics),
            )
            for row in self._search(customer_id, query, login_customer_id)
        ]

    def list_conversion_actions(
        self, customer_id: str, login_customer_id: str | None
    ) -> list[ConversionActionRow]:
        out: list[ConversionActionRow] = []
        for row in self._search(customer_id, CONVERSION_ACTIONS_QUERY, login_customer_id):
            ca = row.conversion_action
            vs = ca.value_settings
            out.append(
                ConversionActionRow(
                    conversion_action_id=str(ca.id),
                    name=ca.name,
                    status=_enum_name(ca.status) or "UNKNOWN",
                    type=_enum_name(ca.type_),
                    category=_enum_name(ca.category),
                    origin=_enum_name(ca.origin),
                    primary_for_goal=_opt(ca, "primary_for_goal"),
                    include_in_conversions_metric=_opt(ca, "include_in_conversions_metric"),
                    counting_type=_enum_name(ca.counting_type),
                    default_value=_opt(vs, "default_value"),
                    default_currency_code=_opt(vs, "default_currency_code") or None,
                    always_use_default_value=_opt(vs, "always_use_default_value"),
                    click_through_lookback_days=_opt(ca, "click_through_lookback_window_days"),
                    view_through_lookback_days=_opt(ca, "view_through_lookback_window_days"),
                )
            )
        return out

    def segment_daily_metrics(
        self, customer_id: str, login_customer_id: str | None, date_from: date, date_to: date
    ) -> list[SegmentDayRow]:
        query = SEGMENT_METRICS_SELECT + _between(date_from, date_to)
        return [
            SegmentDayRow(
                date=date.fromisoformat(row.segments.date),
                hour=int(row.segments.hour),
                device=_enum_name(row.segments.device) or "UNKNOWN",
                metrics=_metric_values(row.metrics),
            )
            for row in self._search(customer_id, query, login_customer_id)
        ]

    def invalid_click_daily_metrics(
        self, customer_id: str, login_customer_id: str | None, date_from: date, date_to: date
    ) -> list[InvalidClickDayRow]:
        query = INVALID_CLICKS_SELECT + _between(date_from, date_to)
        return [
            InvalidClickDayRow(
                campaign_id=str(row.campaign.id),
                date=date.fromisoformat(row.segments.date),
                clicks=int(row.metrics.clicks),
                invalid_clicks=int(row.metrics.invalid_clicks),
            )
            for row in self._search(customer_id, query, login_customer_id)
        ]

    def location_daily_metrics(
        self, customer_id: str, login_customer_id: str | None, date_from: date, date_to: date
    ) -> list[LocationDayRow]:
        window = _between(date_from, date_to)
        out: list[LocationDayRow] = []
        for row in self._search(customer_id, USER_LOCATION_SELECT + window, login_customer_id):
            v = row.user_location_view
            targeted = _opt(v, "targeting_location")
            out.append(
                LocationDayRow(
                    view="user_location",
                    date=date.fromisoformat(row.segments.date),
                    country_criterion_id=str(_opt(v, "country_criterion_id") or 0),
                    dimension="unknown"
                    if targeted is None
                    else ("targeted" if targeted else "not_targeted"),
                    metrics=_metric_values(row.metrics),
                )
            )
        for row in self._search(customer_id, GEOGRAPHIC_SELECT + window, login_customer_id):
            g = row.geographic_view
            out.append(
                LocationDayRow(
                    view="geographic",
                    date=date.fromisoformat(row.segments.date),
                    country_criterion_id=str(_opt(g, "country_criterion_id") or 0),
                    dimension=_enum_name(g.location_type) or "UNKNOWN",
                    metrics=_metric_values(row.metrics),
                )
            )
        return out

    def _search(self, customer_id: str, query: str, login: str | None) -> Iterable[Any]:
        service = self._client(login).get_service("GoogleAdsService")
        return list(self._call(service.search, customer_id=customer_id, query=query))

    def list_accessible_customers(self) -> list[str]:
        service = self._client(None).get_service("CustomerService")
        resp = self._call(service.list_accessible_customers)
        return [normalize_customer_id(rn) for rn in resp.resource_names]

    def get_customer(self, customer_id: str) -> CustomerInfo:
        rows = self._search(customer_id, CUSTOMER_QUERY, None)
        for row in rows:
            c = row.customer
            return CustomerInfo(
                customer_id=normalize_customer_id(str(c.id)),
                descriptive_name=c.descriptive_name or None,
                currency_code=c.currency_code or None,
                time_zone=c.time_zone or None,
                is_manager=bool(c.manager),
                is_test_account=bool(c.test_account),
                status=c.status.name,
            )
        raise AdsError("customer_not_found")

    def list_customer_clients(self, manager_id: str) -> list[ClientNode]:
        rows = self._search(manager_id, CUSTOMER_CLIENT_QUERY, manager_id)
        nodes: list[ClientNode] = []
        for row in rows:
            cc = row.customer_client
            nodes.append(
                ClientNode(
                    customer=CustomerInfo(
                        customer_id=normalize_customer_id(str(cc.id)),
                        descriptive_name=cc.descriptive_name or None,
                        currency_code=cc.currency_code or None,
                        time_zone=cc.time_zone or None,
                        is_manager=bool(cc.manager),
                        is_test_account=bool(cc.test_account),
                        status=cc.status.name,
                    ),
                    level=int(cc.level),
                    hidden=bool(cc.hidden),
                )
            )
        return nodes
