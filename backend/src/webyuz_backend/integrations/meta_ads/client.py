"""Graph API client for the Meta Marketing API, read-only (ADR-030).

Only ``GET`` requests are made. The system user access token is sent as the
``access_token`` parameter, as Meta's official business SDKs do; request URLs
are therefore never logged (``httpx`` logging is silenced in
``logging_setup``) and no exception raised here contains a URL, a response
body or the token. Pagination follows ``paging.cursors.after`` instead of the
``paging.next`` URL, because that URL embeds the token.

Error handling follows Meta's rate-limiting and Insights error references:
throttling codes back off exponentially, intermittent codes are retried, an
invalid token (190) or a permission error stops the request.
"""

from __future__ import annotations

import json
import time
from collections.abc import Callable, Iterator
from datetime import date
from typing import Any

import httpx

from webyuz_backend.integrations.meta_ads.gateway import (
    MetaAdAccountRow,
    MetaApiError,
    MetaCampaignRow,
    MetaIdentity,
    MetaInsightRow,
)

GRAPH_HOST = "https://graph.facebook.com"
API_VERSION = "v27.0"
TIMEOUT = httpx.Timeout(60.0, connect=10.0)
MAX_PAGES = 100
PAGE_LIMIT = 500

# Marketing API rate limiting: 4 (app), 17 (user / ad account), 32 (page),
# 613 (ad account calls), 80000-80014 (business use case).
_RATE_LIMIT_CODES = frozenset({4, 17, 32, 613, 80000, 80003, 80004, 80014})
# Intermittent: 1 (unknown), 2 (service temporarily unavailable).
_TEMPORARY_CODES = frozenset({1, 2})
# Insights: 100/1504018 and 2/1504038 request timed out, 100/1487534 too much data.
_TOO_LARGE_SUBCODES = frozenset({1504018, 1504038, 1487534})

ACCOUNT_FIELDS = "id,account_id,name,currency,timezone_name,account_status,disable_reason,business"
CAMPAIGN_FIELDS = "id,name,status,effective_status,objective,daily_budget,lifetime_budget"
INSIGHT_FIELDS_ACCOUNT = "impressions,clicks,spend,date_start"
INSIGHT_FIELDS_CAMPAIGN = "campaign_id,impressions,clicks,spend,date_start"


def classify(body: Any, status_code: int) -> MetaApiError:
    """Map a Graph API error payload to a stable code (no message text kept)."""
    err = body.get("error") if isinstance(body, dict) else None
    if not isinstance(err, dict):
        retry = status_code >= 500
        return MetaApiError(f"meta_http_{status_code}", retryable=retry)
    code = _int(err.get("code"))
    sub = _int(err.get("error_subcode"))
    message = str(err.get("message") or "")
    if code == 190:
        return MetaApiError("meta_token_invalid")
    if "appsecret_proof" in message:
        return MetaApiError("meta_appsecret_required")
    if sub in _TOO_LARGE_SUBCODES:
        return MetaApiError("meta_request_too_large")
    if code in _RATE_LIMIT_CODES:
        return MetaApiError("meta_rate_limited", retryable=True)
    if code in _TEMPORARY_CODES:
        return MetaApiError("meta_temporary", retryable=True)
    if code == 10 or (code is not None and 200 <= code <= 299) or sub == 3191001:
        return MetaApiError("meta_permission_denied")
    if code == 100:
        return MetaApiError(f"meta_invalid_request:{sub or 0}")
    return MetaApiError(f"meta_api_error:{code or 0}")


def _int(v: Any) -> int | None:
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


def _dict(v: Any) -> dict[str, Any]:
    return v if isinstance(v, dict) else {}


def _str(v: Any) -> str | None:
    return None if v is None else str(v)


class MetaGraphClient:
    def __init__(
        self,
        http: httpx.Client,
        token: str,
        *,
        sleep: Callable[[float], None] = time.sleep,
        max_attempts: int = 4,
    ) -> None:
        self._http = http
        self._token = token
        self._sleep = sleep
        self._max_attempts = max_attempts

    # -- transport -----------------------------------------------------------------

    def _get(self, path: str, params: dict[str, str]) -> dict[str, Any]:
        url = f"{GRAPH_HOST}/{API_VERSION}/{path.lstrip('/')}"
        query = {**params, "access_token": self._token}
        last: MetaApiError | None = None
        for attempt in range(self._max_attempts):
            if attempt:
                self._sleep(min(60.0, 2.0**attempt))
            try:
                resp = self._http.get(url, params=query, timeout=TIMEOUT)
            except httpx.TimeoutException:
                last = MetaApiError("meta_timeout", retryable=True)
                continue
            except httpx.HTTPError:
                last = MetaApiError("meta_network_error", retryable=True)
                continue
            try:
                body = resp.json()
            except ValueError:
                body = None
            if resp.status_code < 400 and isinstance(body, dict) and "error" not in body:
                return body
            last = classify(body, resp.status_code)
            if not last.retryable:
                raise last
        raise last or MetaApiError("meta_network_error", retryable=True)

    def _paged(self, path: str, params: dict[str, str]) -> Iterator[dict[str, Any]]:
        after: str | None = None
        for _ in range(MAX_PAGES):
            page_params = {**params, "limit": str(PAGE_LIMIT)}
            if after:
                page_params["after"] = after
            body = self._get(path, page_params)
            data = body.get("data")
            if isinstance(data, list):
                yield from (row for row in data if isinstance(row, dict))
            paging = _dict(body.get("paging"))
            cursors = _dict(paging.get("cursors"))
            after = cursors.get("after") if paging.get("next") else None
            if not after:
                return
        raise MetaApiError("meta_too_many_pages")

    # -- read operations -----------------------------------------------------------

    def me(self) -> MetaIdentity:
        body = self._get("me", {"fields": "id,name"})
        return MetaIdentity(id=str(body.get("id") or ""), name=_str(body.get("name")))

    def ad_accounts(self) -> list[MetaAdAccountRow]:
        rows: list[MetaAdAccountRow] = []
        for r in self._paged("me/adaccounts", {"fields": ACCOUNT_FIELDS}):
            business = _dict(r.get("business"))
            rows.append(
                MetaAdAccountRow(
                    id=str(r.get("id") or ""),
                    account_id=str(r.get("account_id") or ""),
                    name=_str(r.get("name")),
                    currency=_str(r.get("currency")),
                    timezone_name=_str(r.get("timezone_name")),
                    account_status=_int(r.get("account_status")),
                    disable_reason=_int(r.get("disable_reason")),
                    business_name=_str(business.get("name")),
                )
            )
        return [r for r in rows if r.id.startswith("act_") and r.account_id.isdigit()]

    def campaigns(self, account_id: str) -> list[MetaCampaignRow]:
        return [
            MetaCampaignRow(
                id=str(r.get("id") or ""),
                name=_str(r.get("name")),
                status=_str(r.get("status")),
                effective_status=_str(r.get("effective_status")),
                objective=_str(r.get("objective")),
                daily_budget=_int(r.get("daily_budget")),
                lifetime_budget=_int(r.get("lifetime_budget")),
            )
            for r in self._paged(f"{account_id}/campaigns", {"fields": CAMPAIGN_FIELDS})
            if r.get("id")
        ]

    def daily_insights(
        self, account_id: str, level: str, since: date, until: date
    ) -> list[MetaInsightRow]:
        if level not in ("account", "campaign"):
            raise ValueError(level)
        fields = INSIGHT_FIELDS_CAMPAIGN if level == "campaign" else INSIGHT_FIELDS_ACCOUNT
        params = {
            "level": level,
            "fields": fields,
            "time_increment": "1",
            "time_range": json.dumps({"since": since.isoformat(), "until": until.isoformat()}),
        }
        out: list[MetaInsightRow] = []
        for r in self._paged(f"{account_id}/insights", params):
            try:
                day = date.fromisoformat(str(r.get("date_start")))
            except ValueError:
                continue
            out.append(
                MetaInsightRow(
                    campaign_id=_str(r.get("campaign_id")) if level == "campaign" else None,
                    date=day,
                    impressions=_int(r.get("impressions")) or 0,
                    clicks=_int(r.get("clicks")) or 0,
                    spend=str(r.get("spend") or "0"),
                )
            )
        return out
