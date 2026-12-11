from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class GoogleDiagnosticIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    account_id: str = Field(min_length=1, max_length=36)


class MetaDiagnosticIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    account_id: str | None = Field(default=None, max_length=32)


class CheckOut(BaseModel):
    name: str
    status: Literal["ok", "error", "skipped"]
    rows: int | None
    code: str | None
    detail: str | None
    ms: int


class DiagnosticOut(BaseModel):
    source: Literal["google_ads", "meta_ads"]
    api_version: str
    account_ref: str
    day: str
    started_at: datetime
    operations_used: int
    ok: int
    failed: int
    checks: list[CheckOut]
    text: str
