from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

from webyuz_backend.schemas.common import ApiModel, OutModel

ChangeAction = Literal[
    "pause_keyword", "enable_keyword", "add_campaign_negative", "remove_campaign_negative"
]
ChangeStatus = Literal[
    "draft", "validated", "applying", "applied", "failed", "rejected", "reverted", "interrupted"
]


class FromFindingIn(ApiModel):
    account_id: str = Field(min_length=1, max_length=36)
    fingerprint: str = Field(min_length=1, max_length=600)


class NegativeIn(ApiModel):
    account_id: str = Field(min_length=1, max_length=36)
    campaign_id: str = Field(pattern=r"^\d{1,20}$")
    text: str = Field(min_length=1, max_length=80)
    match_type: Literal["EXACT", "PHRASE"] = "EXACT"


class ChangeEventOut(OutModel):
    event: str
    occurred_at: datetime
    operations: int
    details: dict[str, Any]


class ChangeOut(OutModel):
    id: str
    ads_account_id: str
    action: ChangeAction
    target: dict[str, Any]
    params: dict[str, Any]
    label: str
    risk: Literal["low", "medium", "high"]
    origin: Literal["user", "autopilot"]
    status: ChangeStatus
    finding_fingerprint: str | None
    revert_of_id: str | None
    before: dict[str, Any] | None
    after: dict[str, Any] | None
    error_code: str | None
    created_at: datetime
    validated_at: datetime | None
    approved_at: datetime | None
    applied_at: datetime | None
    reverted_at: datetime | None
    validation_expires_at: datetime | None = None
    events: list[ChangeEventOut] = Field(default_factory=list)


class ChangeList(BaseModel):
    items: list[ChangeOut]
    # True in Assistant and Autopilot mode: the user may apply changes.
    assistant_mode: bool
