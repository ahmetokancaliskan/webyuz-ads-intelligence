from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel

from webyuz_backend.ai.analysis import AccountAnalysis
from webyuz_backend.schemas.common import ApiModel


class AIStatus(BaseModel):
    provider: str
    model: str
    enabled: bool
    key_configured: bool
    secure_store_available: bool
    monthly_budget_usd_micros: int
    month_spent_usd_micros: int
    month_analyses: int


class AIPreview(BaseModel):
    """Exactly what an analysis would send, plus its worst-case cost."""

    account_id: str
    audit_run_id: str
    audited_at: datetime
    system: str
    user: str
    estimated_input_tokens: int
    max_output_tokens: int
    worst_case_usd_micros: int
    remaining_budget_usd_micros: int


class AIAnalyzeIn(ApiModel):
    account_id: str


class AIAnalysisOut(BaseModel):
    id: str
    account_id: str
    audit_run_id: str | None
    created_at: datetime
    provider: str
    model: str
    status: str
    error_code: str | None
    input_tokens: int
    output_tokens: int
    cost_usd_micros: int
    analysis: AccountAnalysis | None
    dropped_refs: int
    # F1 -> {rule_id, entity_label}; K1 -> campaign name (local display only).
    findings: dict[str, dict[str, Any]]
    campaigns: dict[str, str]


class AIAnalysisList(BaseModel):
    items: list[AIAnalysisOut]
