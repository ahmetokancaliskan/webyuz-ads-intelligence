"""Process-wide Google integration wiring (overridable in tests)."""

from __future__ import annotations

import webbrowser
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from webyuz_backend.integrations.google_ads.gateway import AdsCredentials, AdsGateway
from webyuz_backend.integrations.google_auth.flows import FlowRegistry
from webyuz_backend.integrations.google_auth.oauth import (
    GOOGLE_ENDPOINTS,
    HttpFactory,
    OAuthEndpoints,
    default_http_factory,
)

if TYPE_CHECKING:
    from webyuz_backend.integrations.google_ads.mutations import AdsMutator


def _default_gateway(creds: AdsCredentials) -> AdsGateway:
    from webyuz_backend.integrations.google_ads.client import GoogleAdsGateway

    return GoogleAdsGateway(creds)


def _default_mutator(creds: AdsCredentials) -> AdsMutator:
    from webyuz_backend.integrations.google_ads.mutations import GoogleAdsMutator

    return GoogleAdsMutator(creds)


def _open_browser(url: str) -> bool:
    return webbrowser.open(url, new=2)


@dataclass(slots=True)
class GoogleRuntime:
    endpoints: OAuthEndpoints = GOOGLE_ENDPOINTS
    http_factory: HttpFactory = default_http_factory
    open_browser: Callable[[str], bool] = _open_browser
    gateway_factory: Callable[[AdsCredentials], AdsGateway] = _default_gateway
    # Write access (Phase 5); used only by services/changes.py after validation and approval.
    mutator_factory: Callable[[AdsCredentials], AdsMutator] = _default_mutator
    flows: FlowRegistry = field(default_factory=FlowRegistry)
    authorization_timeout_s: float = 300.0
