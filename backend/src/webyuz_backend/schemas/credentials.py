from __future__ import annotations

import re
from datetime import datetime
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field, SecretStr


class CredentialKind(StrEnum):
    # Slot identifiers, not credential values.
    GOOGLE_ADS_DEVELOPER_TOKEN = "google_ads_developer_token"  # noqa: S105  # nosec B105 (slot name, not a secret)
    GOOGLE_OAUTH_CLIENT_ID = "google_oauth_client_id"
    GOOGLE_OAUTH_CLIENT_SECRET = "google_oauth_client_secret"  # noqa: S105  # nosec B105 (slot name, not a secret)
    ANTHROPIC_API_KEY = "anthropic_api_key"
    PAGESPEED_API_KEY = "pagespeed_api_key"
    # Meta Business Manager system user access token, read-only use (ADR-030).
    META_ACCESS_TOKEN = "meta_access_token"  # noqa: S105  # nosec B105 (slot name, not a secret)


_VALIDATORS: dict[CredentialKind, re.Pattern[str]] = {
    CredentialKind.GOOGLE_ADS_DEVELOPER_TOKEN: re.compile(r"^[A-Za-z0-9_\-]{10,100}$"),
    CredentialKind.GOOGLE_OAUTH_CLIENT_ID: re.compile(
        r"^[0-9]{6,30}-[a-z0-9]{10,64}\.apps\.googleusercontent\.com$"
    ),
    CredentialKind.GOOGLE_OAUTH_CLIENT_SECRET: re.compile(r"^[A-Za-z0-9_\-]{10,200}$"),
    CredentialKind.ANTHROPIC_API_KEY: re.compile(r"^sk-ant-[A-Za-z0-9_\-]{20,300}$"),
    # Google API key (Cloud console "API key"); optional for PageSpeed Insights.
    CredentialKind.PAGESPEED_API_KEY: re.compile(r"^AIza[0-9A-Za-z_\-]{35}$"),
    CredentialKind.META_ACCESS_TOKEN: re.compile(r"^[A-Za-z0-9_\-]{40,1024}$"),
}


def validate_credential(kind: CredentialKind, value: str) -> bool:
    return bool(_VALIDATORS[kind].fullmatch(value))


class CredentialIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    value: SecretStr = Field(min_length=1, max_length=2048)


class CredentialStatus(BaseModel):
    kind: CredentialKind
    configured: bool
    updated_at: datetime | None = None


class CredentialsOverview(BaseModel):
    secure_store_available: bool
    backend: str | None
    items: list[CredentialStatus]
