"""Read-only GA4 (Admin + Data API) and Tag Manager API v2 calls (Phase 6, ADR-024).

Plain REST over httpx with a short-lived access token. Every call is a GET except
GA4 ``runReport``, which is a read-only POST. Errors carry only the HTTP status and
Google's machine-readable status/reason, never the response text.

Sources (verified 2026-12-11, see API_CAPABILITY_MATRIX.md):
- Admin API v1beta: accountSummaries.list, properties.keyEvents.list,
  properties.googleAdsLinks.list
- Data API v1beta: properties.runReport (dimension/metric names from the API schema
  and the predefined "Traffic acquisition" report)
- Tag Manager API v2: accounts.list, accounts.containers.list,
  accounts.containers.versions.live; tag type ``awct`` = Google Ads conversion tracking
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import httpx

ADMIN = "https://analyticsadmin.googleapis.com/v1beta"
DATA = "https://analyticsdata.googleapis.com/v1beta"
GTM = "https://tagmanager.googleapis.com/tagmanager/v2"
TIMEOUT = httpx.Timeout(30.0)

# Tag Manager API: 0.25 queries per second per project (25 per 100 s window).
GTM_PAUSE_S = 4.0
GTM_MAX_ACCOUNTS = 6
ADS_CONVERSION_TAG = "awct"
ADS_REMARKETING_TAG = "sp"
TRAFFIC_DIMENSIONS = ("sessionSource", "sessionMedium", "sessionCampaignName")
TRAFFIC_METRICS = ("sessions", "engagedSessions", "keyEvents")
TRAFFIC_ROWS_KEPT = 25


class MeasurementError(Exception):
    """``code``: permission_denied, not_found, api_disabled, quota_exceeded,
    unauthenticated, network_error, bad_response or http_<status>."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


def _error_code(resp: httpx.Response) -> str:
    status, reasons = "", set()
    try:
        err = resp.json().get("error", {})
        status = str(err.get("status", ""))
        for d in err.get("details", []) or []:
            if isinstance(d, dict) and isinstance(d.get("reason"), str):
                reasons.add(d["reason"])
        for e in err.get("errors", []) or []:
            if isinstance(e, dict) and isinstance(e.get("reason"), str):
                reasons.add(e["reason"])
    except (ValueError, AttributeError):
        pass
    if reasons & {"SERVICE_DISABLED", "accessNotConfigured"}:
        return "api_disabled"
    if (
        resp.status_code == 429
        or status == "RESOURCE_EXHAUSTED"
        or reasons
        & {
            "RATE_LIMIT_EXCEEDED",
            "rateLimitExceeded",
            "userRateLimitExceeded",
            "quotaExceeded",
        }
    ):
        return "quota_exceeded"
    if resp.status_code == 401:
        return "unauthenticated"
    if resp.status_code == 403:
        return "permission_denied"
    if resp.status_code == 404:
        return "not_found"
    return f"http_{resp.status_code}"


class MeasurementClient:
    def __init__(
        self,
        http: httpx.Client,
        access_token: str,
        *,
        sleep: Callable[[float], None],
    ) -> None:
        self._http = http
        self._headers = {"Authorization": f"Bearer {access_token}"}
        self._sleep = sleep
        self._gtm_calls = 0
        self.requests = 0

    def __repr__(self) -> str:
        return "MeasurementClient(<redacted>)"

    def _call(self, method: str, url: str, **kw: Any) -> dict[str, Any]:
        self.requests += 1
        try:
            resp = self._http.request(method, url, headers=self._headers, timeout=TIMEOUT, **kw)
        except httpx.HTTPError:
            raise MeasurementError("network_error") from None
        if resp.status_code >= 400:
            raise MeasurementError(_error_code(resp))
        try:
            body = resp.json()
        except ValueError:
            raise MeasurementError("bad_response") from None
        if not isinstance(body, dict):
            raise MeasurementError("bad_response")
        return body

    def _gtm(self, url: str, params: dict[str, str] | None = None) -> dict[str, Any]:
        if self._gtm_calls:
            self._sleep(GTM_PAUSE_S)
        self._gtm_calls += 1
        return self._call("GET", url, params=params)

    # -- GA4 ---------------------------------------------------------------
    def ga4_key_events(self, property_id: str) -> list[dict[str, Any]]:
        body = self._call(
            "GET", f"{ADMIN}/properties/{property_id}/keyEvents", params={"pageSize": "200"}
        )
        return [
            {
                "event_name": str(k.get("eventName", "")),
                "counting_method": k.get("countingMethod"),
                "custom": bool(k.get("custom")),
            }
            for k in body.get("keyEvents", []) or []
            if isinstance(k, dict)
        ]

    def ga4_ads_links(self, property_id: str) -> list[dict[str, Any]]:
        body = self._call(
            "GET",
            f"{ADMIN}/properties/{property_id}/googleAdsLinks",
            params={"pageSize": "200"},
        )
        return [
            {
                "customer_id": str(link.get("customerId", "")).replace("-", ""),
                "manager": bool(link.get("canManageClients")),
                "ads_personalization": link.get("adsPersonalizationEnabled"),
            }
            for link in body.get("googleAdsLinks", []) or []
            if isinstance(link, dict)
        ]

    def ga4_traffic(self, property_id: str) -> dict[str, Any]:
        """Sessions, engaged sessions and key events by source / medium / campaign,
        last 28 complete days (property time zone)."""
        body = self._call(
            "POST",
            f"{DATA}/properties/{property_id}:runReport",
            json={
                "dateRanges": [{"startDate": "28daysAgo", "endDate": "yesterday"}],
                "dimensions": [{"name": d} for d in TRAFFIC_DIMENSIONS],
                "metrics": [{"name": m} for m in TRAFFIC_METRICS],
                "orderBys": [{"metric": {"metricName": "sessions"}, "desc": True}],
                "limit": "250",
            },
        )
        rows: list[dict[str, Any]] = []
        try:
            for r in body.get("rows", []) or []:
                dims = [d.get("value", "") for d in r.get("dimensionValues", [])]
                mets = [m.get("value", "0") for m in r.get("metricValues", [])]
                rows.append(
                    {
                        "source": dims[0],
                        "medium": dims[1],
                        "campaign": dims[2],
                        "sessions": int(float(mets[0])),
                        "engaged_sessions": int(float(mets[1])),
                        "key_events": float(mets[2]),
                    }
                )
        except (IndexError, TypeError, ValueError, AttributeError):
            raise MeasurementError("bad_response") from None
        google_cpc = sum(
            r["sessions"] for r in rows if r["source"] == "google" and r["medium"] == "cpc"
        )
        return {
            "date_range": "28daysAgo..yesterday",
            "row_count": int(body.get("rowCount") or 0),
            "rows": rows[:TRAFFIC_ROWS_KEPT],
            "sessions": sum(r["sessions"] for r in rows),
            "key_events": sum(r["key_events"] for r in rows),
            "google_cpc_sessions": google_cpc,
            "rows_complete": len(rows) >= int(body.get("rowCount") or 0),
        }

    # -- Tag Manager ---------------------------------------------------------
    def gtm_find_container(self, public_id: str) -> dict[str, Any] | None:
        """Find a container by its public id (GTM-XXXX) among the user's GTM accounts.
        Looks at most at ``GTM_MAX_ACCOUNTS`` accounts (the API is slow-rated)."""
        accounts = self._gtm(f"{GTM}/accounts").get("account", []) or []
        for acc in accounts[:GTM_MAX_ACCOUNTS]:
            path = acc.get("path") if isinstance(acc, dict) else None
            if not isinstance(path, str) or not path.startswith("accounts/"):
                continue
            for c in self._gtm(f"{GTM}/{path}/containers").get("container", []) or []:
                if isinstance(c, dict) and str(c.get("publicId", "")).upper() == public_id:
                    return {
                        "path": str(c.get("path", "")),
                        "public_id": public_id,
                        "name": str(c.get("name", "")),
                        "usage_context": list(c.get("usageContext", []) or []),
                    }
        return None

    def gtm_live_version(self, container_path: str) -> dict[str, Any]:
        if not container_path.startswith("accounts/") or "/containers/" not in container_path:
            raise MeasurementError("bad_response")
        v = self._gtm(f"{GTM}/{container_path}/versions:live")
        tags = [t for t in v.get("tag", []) or [] if isinstance(t, dict)]
        return {
            "version_id": str(v.get("containerVersionId", "")),
            "version_name": str(v.get("name", "")),
            "tags": [
                {
                    "name": str(t.get("name", ""))[:200],
                    "type": str(t.get("type", ""))[:64],
                    "paused": bool(t.get("paused")),
                }
                for t in tags[:200]
            ],
            "triggers": len(v.get("trigger", []) or []),
            "variables": len(v.get("variable", []) or []),
        }
