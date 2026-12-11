"""Built-in sector profiles (Phase 4).

A profile tells the audit and the AI what is normal for a kind of business:
its main conversion, whether it serves a local area, which search phrases are
off-topic for it, which "free"/"how to" phrases are legitimate offers there,
and a starter list of negative keywords for the user to review.

Profiles are data, not rules: they only refine existing rules (ST-002, ST-003,
CMP-005) and drive ST-008 (sector-irrelevant search terms). Phrases are matched
as whole words on ``text.search_key`` (case and Turkish accents folded), the
same way as ``audit.lexicon``.

Built-ins live here, versioned with the code. A non-empty
``sector_profiles.definition`` in the database overrides the built-in (custom
profiles, later). Lists are deliberately short and conservative: a negative
keyword that blocks paying customers costs more than a wasted click.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, ValidationError
from sqlalchemy.orm import Session

from webyuz_backend.db.models import SectorProfile
from webyuz_backend.text import search_key

BUILTIN_VERSION = 1

Kpi = Literal["calls", "leads", "bookings", "sales"]


class SectorDefinition(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    primary_kpi: Kpi
    # Serves customers in a defined area (location precision matters).
    local_service: bool
    # Phone calls are the main way customers convert.
    phone_first: bool
    # Phrases that are legitimate offers in this sector, so "free" / "how to"
    # matches containing them are not flagged (e.g. "ücretsiz keşif").
    free_allowed: tuple[str, ...] = ()
    info_allowed: tuple[str, ...] = ()
    # Off-topic intents for this sector (ST-008).
    irrelevant: tuple[str, ...] = ()
    # Starter negative keyword ideas shown to the user; never applied automatically.
    negative_ideas: tuple[str, ...] = ()


_COMMON_NEGATIVES = ("iş ilanı", "eleman", "maaş", "staj", "kurs", "nasıl yapılır")

BUILTIN: dict[str, SectorDefinition] = {
    "taxi": SectorDefinition(
        primary_kpi="calls",
        local_service=True,
        phone_first=True,
        irrelevant=("taksi plakası", "plaka fiyatları", "taksi durağı devren", "taksimetre"),
        negative_ideas=(*_COMMON_NEGATIVES, "plaka", "devren", "taksimetre", "şoför aranıyor"),
    ),
    "vip_transfer": SectorDefinition(
        primary_kpi="calls",
        local_service=True,
        phone_first=True,
        irrelevant=("satılık vito", "kiralık minibüs servis ihalesi", "araç alım satım"),
        negative_ideas=(*_COMMON_NEGATIVES, "satılık", "ikinci el", "ihale", "şoför aranıyor"),
    ),
    "cleaning": SectorDefinition(
        primary_kpi="calls",
        local_service=True,
        phone_first=True,
        free_allowed=("ücretsiz keşif", "ücretsiz fiyat"),
        info_allowed=("ne kadar sürer",),
        irrelevant=("temizlik malzemesi", "deterjan", "toptan temizlik", "temizlik robotu"),
        negative_ideas=(*_COMMON_NEGATIVES, "malzeme", "deterjan", "toptan", "robot süpürge"),
    ),
    "florist": SectorDefinition(
        primary_kpi="sales",
        local_service=True,
        phone_first=False,
        info_allowed=("anlamı", "anlamları"),
        irrelevant=("çiçek tohumu", "çiçek boyama", "çiçek çizimi", "yapay çiçek toptan"),
        negative_ideas=(*_COMMON_NEGATIVES, "tohum", "boyama", "çizim", "toptan"),
    ),
    "events": SectorDefinition(
        primary_kpi="leads",
        local_service=True,
        phone_first=True,
        free_allowed=("ücretsiz keşif",),
        irrelevant=("organizasyon şeması", "organizasyon yapısı", "örgüt yapısı"),
        negative_ideas=(*_COMMON_NEGATIVES, "şema", "örgüt", "diploma", "bölümü"),
    ),
    "beauty_center": SectorDefinition(
        primary_kpi="bookings",
        local_service=True,
        phone_first=False,
        free_allowed=("ücretsiz analiz", "ücretsiz cilt analizi", "ücretsiz deneme"),
        irrelevant=("cihaz satışı", "lazer cihazı fiyatı", "güzellik uzmanlığı bölümü"),
        negative_ideas=(*_COMMON_NEGATIVES, "cihaz satışı", "sertifika", "bölümü", "evde"),
    ),
    "hairdresser": SectorDefinition(
        primary_kpi="bookings",
        local_service=True,
        phone_first=True,
        irrelevant=("saç makası satışı", "kuaför koltuğu", "kuaförlük belgesi"),
        negative_ideas=(*_COMMON_NEGATIVES, "makas", "koltuk", "belgesi", "malzeme"),
    ),
    "dental_clinic": SectorDefinition(
        primary_kpi="bookings",
        local_service=True,
        phone_first=True,
        free_allowed=("ücretsiz muayene", "ücretsiz kontrol"),
        info_allowed=("ne kadar sürer",),
        irrelevant=(
            "diş hekimliği fakültesi",
            "diş hekimliği taban puanları",
            "diş teknisyeni",
            "diş protez teknikeri",
            "diş hekimi maaşları",
        ),
        negative_ideas=(
            *_COMMON_NEGATIVES,
            "fakültesi",
            "taban puanları",
            "teknisyeni",
            "teknikeri",
            "ders notları",
        ),
    ),
    "health": SectorDefinition(
        primary_kpi="bookings",
        local_service=True,
        phone_first=True,
        free_allowed=("ücretsiz muayene",),
        irrelevant=("tıp fakültesi", "hemşirelik bölümü", "taban puanları", "tus"),
        negative_ideas=(*_COMMON_NEGATIVES, "fakültesi", "bölümü", "taban puanları", "tez"),
    ),
    "technical_service": SectorDefinition(
        primary_kpi="calls",
        local_service=True,
        phone_first=True,
        free_allowed=("ücretsiz servis", "ücretsiz arıza tespiti"),
        info_allowed=("arıza kodu", "arıza kodları", "hata kodu"),
        irrelevant=("yedek parça toptan", "servis programı", "servis yazılımı"),
        negative_ideas=(*_COMMON_NEGATIVES, "toptan", "yazılımı", "kullanım kılavuzu", "pdf"),
    ),
    "ac_service": SectorDefinition(
        primary_kpi="calls",
        local_service=True,
        phone_first=True,
        free_allowed=("ücretsiz keşif", "ücretsiz montaj"),
        info_allowed=("arıza kodu", "arıza kodları", "hata kodu"),
        irrelevant=("klima kumandası", "klima kumanda kodu", "araç kliması gazı"),
        negative_ideas=(*_COMMON_NEGATIVES, "kumanda", "kılavuzu", "pdf", "oto klima"),
    ),
    "boiler_service": SectorDefinition(
        primary_kpi="calls",
        local_service=True,
        phone_first=True,
        free_allowed=("ücretsiz keşif",),
        info_allowed=("arıza kodu", "arıza kodları", "hata kodu"),
        irrelevant=("kombi kullanım kılavuzu", "kombi kampanyası", "doğalgaz faturası"),
        negative_ideas=(*_COMMON_NEGATIVES, "kılavuzu", "pdf", "fatura", "abonelik"),
    ),
    "real_estate": SectorDefinition(
        primary_kpi="leads",
        local_service=True,
        phone_first=True,
        free_allowed=("ücretsiz ekspertiz", "ücretsiz değerleme"),
        irrelevant=("emlakçılık belgesi", "emlak vergisi", "emlak vergisi sorgulama"),
        negative_ideas=(*_COMMON_NEGATIVES, "belgesi", "vergisi", "sorgulama", "sınavı"),
    ),
    "legal": SectorDefinition(
        primary_kpi="leads",
        local_service=True,
        phone_first=True,
        free_allowed=("ücretsiz avukat", "ücretsiz hukuki danışmanlık"),
        info_allowed=("dilekçe örneği",),
        irrelevant=("hukuk fakültesi", "avukatlık sınavı", "stajyer avukat", "baro staj"),
        negative_ideas=(*_COMMON_NEGATIVES, "fakültesi", "sınavı", "stajyer", "ders notu"),
    ),
    "automotive": SectorDefinition(
        primary_kpi="leads",
        local_service=True,
        phone_first=True,
        irrelevant=("araba oyunu", "oyuncak araba", "araba boyama", "ehliyet sınavı"),
        negative_ideas=(*_COMMON_NEGATIVES, "oyunu", "oyuncak", "boyama", "ehliyet"),
    ),
    "furniture": SectorDefinition(
        primary_kpi="sales",
        local_service=False,
        phone_first=False,
        irrelevant=("mobilya çizimi", "mobilya tasarım programı", "ikinci el mobilya alan"),
        negative_ideas=(*_COMMON_NEGATIVES, "çizimi", "programı", "ikinci el", "hurda"),
    ),
    "restaurant": SectorDefinition(
        primary_kpi="bookings",
        local_service=True,
        phone_first=True,
        info_allowed=("menü",),
        irrelevant=("tarifi", "yemek tarifi", "restoran devren", "restoran ruhsatı"),
        negative_ideas=(*_COMMON_NEGATIVES, "tarifi", "devren", "ruhsatı", "aşçı aranıyor"),
    ),
    "ecommerce": SectorDefinition(
        primary_kpi="sales",
        local_service=False,
        phone_first=False,
        free_allowed=("ücretsiz kargo",),
        irrelevant=("e ticaret sitesi kurma", "e ticaret kursu", "dropshipping nasıl"),
        negative_ideas=(*_COMMON_NEGATIVES, "site kurma", "dropshipping", "eğitimi"),
    ),
    "general_services": SectorDefinition(
        primary_kpi="leads",
        local_service=True,
        phone_first=True,
        free_allowed=("ücretsiz keşif",),
        negative_ideas=_COMMON_NEGATIVES,
    ),
}


def definition_for(session: Session, code: str | None) -> SectorDefinition | None:
    """The sector's profile: a valid custom definition from the database, else
    the built-in one, else None (unknown or no sector)."""
    if not code:
        return None
    row = session.get(SectorProfile, code)
    if row is not None and row.definition:
        try:
            return SectorDefinition.model_validate(row.definition)
        except ValidationError:
            pass  # a broken custom definition never disables the built-in
    return BUILTIN.get(code)


def contains_phrase(text: str, phrases: tuple[str, ...]) -> str | None:
    """The first phrase found as whole words in ``text`` (accent/case folded)."""
    words = search_key(text).split()
    for phrase in phrases:
        p = search_key(phrase).split()
        n = len(p)
        if n and any(words[i : i + n] == p for i in range(len(words) - n + 1)):
            return " ".join(p)
    return None
