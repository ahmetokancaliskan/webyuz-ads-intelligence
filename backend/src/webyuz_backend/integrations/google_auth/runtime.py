"""Process-wide Google integration wiring (overridable in tests)."""

from __future__ import annotations

import webbrowser
from collections.abc import Callable
from dataclasses import dataclass, field

from webyuz_backend.integrations.google_ads.gateway import AdsCredentials, AdsGateway
from webyuz_backend.integrations.google_auth.flows import FlowRegistry
from webyuz_backend.integrations.google_auth.oauth import (
    GOOGLE_ENDPOINTS,
    HttpFactory,
    OAuthEndpoints,
    default_http_factory,
)


def _default_gateway(creds: AdsCredentials) -> AdsGateway:
    from webyuz_backend.integrations.google_ads.client import GoogleAdsGateway

    return GoogleAdsGateway(creds)


def _open_browser(url: str) -> bool:
    return webbrowser.open(url, new=2)


@dataclass(slots=True)
class GoogleRuntime:
    endpoints: OAuthEndpoints = GOOGLE_ENDPOINTS
    http_factory: HttpFactory = default_http_factory
    open_browser: Callable[[str], bool] = _open_browser
    gateway_factory: Callable[[AdsCredentials], AdsGateway] = _default_gateway
    flows: FlowRegistry = field(default_factory=FlowRegistry)
    authorization_timeout_s: float = 300.0
