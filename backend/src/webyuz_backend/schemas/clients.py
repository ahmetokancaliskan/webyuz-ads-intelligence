from __future__ import annotations

import re
from datetime import datetime
from typing import Annotated

from pydantic import AfterValidator, Field

from webyuz_backend.schemas.common import (
    ApiModel,
    Currency,
    Ga4PropertyId,
    GtmContainerId,
    Micros,
    Name,
    OutModel,
    Phone,
    ShortText,
    StrList,
    Website,
)
from webyuz_backend.sectors import SectorDefinition

DAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
_HHMM = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$|^24:00$")


def _hours(v: dict[str, list[dict[str, str]]]) -> dict[str, list[dict[str, str]]]:
    for day, ranges in v.items():
        if day not in DAYS:
            raise ValueError(f"geçersiz gün: {day}")
        if len(ranges) > 6:
            raise ValueError("bir gün için en fazla 6 aralık")
        for r in ranges:
            if set(r) != {"open", "close"}:
                raise ValueError("aralık open/close alanlarından oluşmalı")
            if not (_HHMM.match(r["open"]) and _HHMM.match(r["close"])):
                raise ValueError("saat biçimi HH:MM olmalı")
            if r["open"] >= r["close"]:
                raise ValueError("kapanış saati açılıştan sonra olmalı")
    return v


BusinessHours = Annotated[dict[str, list[dict[str, str]]], AfterValidator(_hours)]
Notes = Annotated[str, Field(max_length=10_000)]
TagName = Annotated[ShortText, Field(max_length=64)]


class ClientProfileFields(ApiModel):
    # Links the client to one Google Ads account (target CPA, budget, hours and areas
    # are then used by the audit). One account belongs to at most one client.
    ads_account_id: Annotated[str, Field(min_length=1, max_length=36)] | None = None
    ga4_property_id: Ga4PropertyId | None = None
    gtm_container_id: GtmContainerId | None = None
    gbp_location_name: Annotated[str, Field(max_length=255)] | None = None
    target_city: ShortText | None = None
    target_districts: StrList = Field(default_factory=list)
    service_areas: StrList = Field(default_factory=list)
    excluded_areas: StrList = Field(default_factory=list)
    monthly_budget_micros: Micros | None = None
    target_cpa_micros: Micros | None = None
    budget_currency: Currency | None = None
    conversion_types: StrList = Field(default_factory=list)
    business_hours: BusinessHours = Field(default_factory=dict)
    services: StrList = Field(default_factory=list)


class ClientCreate(ApiModel):
    name: Name
    sector_code: Annotated[str, Field(max_length=48)] | None = None
    phone: Phone | None = None
    website: Website | None = None
    notes: Notes | None = None
    tags: Annotated[list[TagName], Field(max_length=30)] = Field(default_factory=list)
    profile: ClientProfileFields = Field(default_factory=ClientProfileFields)


class ClientUpdate(ApiModel):
    name: Name | None = None
    sector_code: Annotated[str, Field(max_length=48)] | None = None
    phone: Phone | None = None
    website: Website | None = None
    notes: Notes | None = None
    archived: bool | None = None
    tags: Annotated[list[TagName], Field(max_length=30)] | None = None
    profile: ClientProfileFields | None = None


class TagOut(OutModel):
    id: str
    name: str
    color: str | None


class ClientProfileOut(OutModel):
    ads_account_id: str | None
    ga4_property_id: str | None
    gtm_container_id: str | None
    gbp_location_name: str | None
    target_city: str | None
    target_districts: list[str]
    service_areas: list[str]
    excluded_areas: list[str]
    monthly_budget_micros: int | None
    target_cpa_micros: int | None
    budget_currency: str | None
    conversion_types: list[str]
    business_hours: dict[str, list[dict[str, str]]]
    services: list[str]


class ClientOut(OutModel):
    id: str
    name: str
    sector_code: str | None
    phone: str | None
    website: str | None
    notes: str | None
    archived: bool
    created_at: datetime
    updated_at: datetime
    tags: list[TagOut]
    profile: ClientProfileOut | None


class ClientList(OutModel):
    items: list[ClientOut]
    total: int


class SectorOut(OutModel):
    code: str
    name_tr: str
    name_en: str
    # Effective profile (custom definition or built-in); None if the sector has none.
    profile: SectorDefinition | None = None
