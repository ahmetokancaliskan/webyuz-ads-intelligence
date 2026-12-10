from __future__ import annotations

import re
from typing import Annotated
from urllib.parse import urlsplit

from pydantic import AfterValidator, BaseModel, ConfigDict, Field

from webyuz_backend.text import clean_text


class ApiModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class OutModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)


def _clean(v: str) -> str:
    return clean_text(v)


def _phone(v: str) -> str:
    """Normalise to E.164. Turkish national formats are accepted and prefixed with +90."""
    digits = re.sub(r"[\s().\-]", "", v)
    if digits.startswith("00"):
        digits = "+" + digits[2:]
    if re.fullmatch(r"0[2-5]\d{9}", digits):
        digits = "+90" + digits[1:]
    elif re.fullmatch(r"[2-5]\d{9}", digits):
        digits = "+90" + digits
    elif re.fullmatch(r"90[2-5]\d{9}", digits):
        digits = "+" + digits
    if not re.fullmatch(r"\+[1-9]\d{6,14}", digits):
        raise ValueError("geçersiz telefon numarası")
    return digits


def _website(v: str) -> str:
    if len(v) > 2048:
        raise ValueError("URL çok uzun")
    if not re.match(r"^https?://", v, re.IGNORECASE):
        v = "https://" + v
    parts = urlsplit(v)
    if parts.scheme.lower() not in {"http", "https"} or not parts.hostname:
        raise ValueError("geçersiz web sitesi adresi")
    if parts.username or parts.password:
        raise ValueError("URL kullanıcı bilgisi içeremez")
    host = parts.hostname
    if "." not in host or not re.fullmatch(r"[a-z0-9.\-]+", host.encode("idna").decode()):
        raise ValueError("geçersiz alan adı")
    return v


def _customer_id(v: str) -> str:
    digits = v.replace("-", "").replace(" ", "")
    if not re.fullmatch(r"\d{10}", digits):
        raise ValueError("Google Ads Customer ID 10 haneli olmalıdır (ör. 123-456-7890)")
    return digits


CleanStr = Annotated[str, AfterValidator(_clean)]
Name = Annotated[str, Field(min_length=1, max_length=200), AfterValidator(_clean)]
ShortText = Annotated[str, Field(min_length=1, max_length=100), AfterValidator(_clean)]
Phone = Annotated[str, Field(max_length=32), AfterValidator(_phone)]
Website = Annotated[str, Field(max_length=2048), AfterValidator(_website)]
CustomerId = Annotated[str, AfterValidator(_customer_id)]
Currency = Annotated[str, Field(pattern=r"^[A-Z]{3}$")]
Micros = Annotated[int, Field(ge=0, le=10**15)]
Ga4PropertyId = Annotated[str, Field(pattern=r"^\d{6,12}$")]
GtmContainerId = Annotated[str, Field(pattern=r"^GTM-[A-Z0-9]{4,10}$")]
StrList = Annotated[list[ShortText], Field(max_length=200)]
