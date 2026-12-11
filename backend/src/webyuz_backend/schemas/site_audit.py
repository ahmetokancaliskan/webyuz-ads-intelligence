from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

from webyuz_backend.schemas.common import ApiModel, OutModel


class SiteAuditIn(ApiModel):
    client_id: str = Field(min_length=1, max_length=36)
    pagespeed: bool = False
    measurement: bool = False


class SitePageOut(OutModel):
    source: Literal["site", "ad"]
    is_home: bool
    url: str
    final_url: str
    status_code: int | None
    error_code: str | None
    redirects: list[str]
    elapsed_ms: int
    bytes: int
    facts: dict[str, Any] | None


class SiteFindingOut(BaseModel):
    rule_id: str
    severity: Literal["critical", "high", "medium", "low", "info"]
    url: str
    evidence: dict[str, Any]


class SiteAuditOut(OutModel):
    id: str
    client_id: str
    ads_account_id: str | None
    start_url: str | None
    status: Literal["queued", "running", "succeeded", "failed"]
    error_code: str | None
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None
    requests: int
    findings: list[SiteFindingOut]
    with_pagespeed: bool
    pagespeed: dict[str, Any] | None
    with_measurement: bool
    measurement: dict[str, Any] | None
    pages: list[SitePageOut]
