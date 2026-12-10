from __future__ import annotations

from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

from webyuz_backend.schemas.common import ApiModel


class AuditRunRequest(ApiModel):
    account_id: str = Field(min_length=1, max_length=36)


class FindingOut(BaseModel):
    fingerprint: str
    rule_id: str
    rule_version: int
    category: str
    severity: Literal["critical", "high", "medium", "low", "info"]
    confidence: float
    entity_type: str
    entity_id: str
    entity_label: str
    evidence: dict[str, Any]
    impact_low_micros: int | None
    impact_high_micros: int | None
    state: Literal["accepted", "rejected", "snoozed"] | None
    snooze_until: datetime | None


class AuditRunOut(BaseModel):
    id: str
    account_id: str
    currency_code: str | None
    started_at: datetime
    date_from: date
    date_to: date
    rule_set_version: str
    health_score: int | None
    coverage: float
    category_scores: dict[str, int | None]
    skipped_rules: list[dict[str, str]]
    rules_run: int
    findings: list[FindingOut]


class FindingStateRequest(ApiModel):
    account_id: str = Field(min_length=1, max_length=36)
    fingerprint: str = Field(min_length=1, max_length=600)
    status: Literal["accepted", "rejected", "snoozed"] | None
    snooze_days: int | None = Field(default=None, ge=1, le=180)


class InboxItem(BaseModel):
    account_id: str
    account_name: str | None
    customer_id: str
    currency_code: str | None
    audited_at: datetime
    finding: FindingOut


class InboxOut(BaseModel):
    accounts_audited: int
    total: int
    items: list[InboxItem]
