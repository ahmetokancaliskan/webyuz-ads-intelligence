from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel


class AutopilotCandidateOut(BaseModel):
    fingerprint: str
    rule_id: str
    entity_label: str
    confidence: float
    impact_high_micros: int | None


class AutopilotAccountOut(BaseModel):
    account_id: str
    customer_id: str
    account_name: str | None
    currency_code: str | None
    enrolled: bool
    used_24h: int
    last_synced_at: datetime | None
    data_fresh: bool
    # What the autopilot would act on now, from the latest audit (nothing is created).
    candidates: list[AutopilotCandidateOut]


class AutopilotStatusOut(BaseModel):
    active: bool
    rules: list[str]
    daily_limit: int
    min_confidence: float
    accounts: list[AutopilotAccountOut]


class AutopilotRunAccountOut(BaseModel):
    account_id: str
    applied: int
    stopped: str | None
    skipped: str | None


class AutopilotRunOut(BaseModel):
    accounts: list[AutopilotRunAccountOut]
