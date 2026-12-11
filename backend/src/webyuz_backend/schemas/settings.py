from __future__ import annotations

from enum import StrEnum
from typing import Literal

from pydantic import Field, field_validator

from webyuz_backend.schemas.common import ApiModel


class OperatingMode(StrEnum):
    AUDIT = "audit"  # read-only (default)
    ASSISTANT = "assistant"  # Phase 5
    AUTOPILOT = "autopilot"  # Phase 8+


AVAILABLE_MODES = frozenset({OperatingMode.AUDIT, OperatingMode.ASSISTANT})


class AppSettings(ApiModel):
    language: Literal["tr", "en"] = "tr"
    theme: Literal["system", "light", "dark"] = "system"
    operating_mode: OperatingMode = OperatingMode.AUDIT
    table_density: Literal["compact", "comfortable"] = "compact"
    # Google Ads API operations the app may spend in any rolling 24 h. Explorer
    # access allows 2,880/day on production accounts; keep headroom.
    ads_daily_operation_budget: int = Field(default=2000, ge=50, le=1_000_000)
    sync_backfill_days: int = Field(default=30, ge=7, le=90)
    # Background sync of every reachable account. Off until the user turns it on.
    auto_sync_enabled: bool = False
    auto_sync_interval_hours: int = Field(default=24, ge=6, le=168)
    # AI analysis (Phase 4): off until the user turns it on; every call is still
    # started by the user, and blocked once this month's spend would pass the cap.
    ai_enabled: bool = False
    ai_monthly_budget_usd: int = Field(default=10, ge=1, le=1000)


class AppSettingsPatch(ApiModel):
    language: Literal["tr", "en"] | None = None
    theme: Literal["system", "light", "dark"] | None = None
    operating_mode: OperatingMode | None = None
    table_density: Literal["compact", "comfortable"] | None = None
    ads_daily_operation_budget: int | None = Field(default=None, ge=50, le=1_000_000)
    sync_backfill_days: int | None = Field(default=None, ge=7, le=90)
    auto_sync_enabled: bool | None = None
    auto_sync_interval_hours: int | None = Field(default=None, ge=6, le=168)
    ai_enabled: bool | None = None
    ai_monthly_budget_usd: int | None = Field(default=None, ge=1, le=1000)

    @field_validator("operating_mode")
    @classmethod
    def _mode_available(cls, v: OperatingMode | None) -> OperatingMode | None:
        if v is not None and v not in AVAILABLE_MODES:
            raise ValueError(
                "Bu çalışma modu henüz kullanılamıyor. Otomatik pilot Phase 8 ile gelecek."
            )
        return v
