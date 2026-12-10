from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel

from webyuz_backend.schemas.common import OutModel


class AuthorizationStartOut(BaseModel):
    flow_id: str
    authorization_url: str
    browser_opened: bool


class AuthorizationFlowOut(BaseModel):
    flow_id: str
    status: Literal["pending", "completed", "failed", "cancelled"]
    error_code: str | None = None
    connection_id: str | None = None


class ConnectionOut(OutModel):
    id: str
    email: str
    status: Literal["active", "needs_reauth", "revoked", "error"]
    granted_scopes: list[str]
    last_checked_at: datetime | None
    last_discovered_at: datetime | None
    last_error_code: str | None
    created_at: datetime
    account_count: int = 0


class DiscoveryFailureOut(BaseModel):
    customer_id: str
    error_code: str


class DiscoveryOut(BaseModel):
    accessible: int
    accounts_total: int
    new_accounts: int
    removed_paths: int
    failed: list[DiscoveryFailureOut]
    operations_used: int


class AccessPathOut(BaseModel):
    connection_id: str
    connection_email: str
    login_customer_id: str | None
    hidden: bool
    last_verified_at: datetime | None


class AdsAccountOut(BaseModel):
    id: str
    customer_id: str
    descriptive_name: str | None
    currency_code: str | None
    time_zone: str | None
    is_manager: bool
    is_test_account: bool
    status: str | None
    last_synced_at: datetime | None = None
    access: list[AccessPathOut]


class RemoveOut(BaseModel):
    revoked: bool
