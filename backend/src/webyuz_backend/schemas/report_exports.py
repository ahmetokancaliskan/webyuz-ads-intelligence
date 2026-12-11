from __future__ import annotations

from datetime import date, datetime
from typing import Literal

from pydantic import Field

from webyuz_backend.schemas.common import ApiModel, OutModel


class ReportExportIn(ApiModel):
    client_id: str = Field(min_length=1, max_length=36)
    date_from: date
    date_to: date
    language: Literal["tr", "en"] = "tr"
    format: Literal["csv", "xlsx", "pdf"] = "pdf"


class ReportExportOut(OutModel):
    id: str
    client_id: str
    ads_account_id: str | None
    date_from: date
    date_to: date
    language: str
    format: str
    file_name: str
    bytes: int
    sha256: str
    coverage_complete: bool
    created_at: datetime
