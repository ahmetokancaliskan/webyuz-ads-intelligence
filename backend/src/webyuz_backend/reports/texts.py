"""Report texts (TR source, EN translation). Rule titles, severities and audit
categories come from the UI texts via ``rule_titles.json`` (kept in step by a
frontend test), so a rule has one title everywhere."""

from __future__ import annotations

import json
from functools import cache
from pathlib import Path
from typing import Any, Literal

Language = Literal["tr", "en"]

LABELS: dict[str, dict[str, str]] = {
    "tr": {
        "title": "Google Ads performans raporu",
        "client": "Müşteri",
        "account": "Google Ads hesabı",
        "currency": "Para birimi",
        "period": "Dönem",
        "previous": "Önceki dönem",
        "generated": "Oluşturulma",
        "synced": "Son senkronize edilen gün",
        "coverage_incomplete": (
            "Uyarı: Seçilen dönemin bir kısmı senkronize edilmemiş; rakamlar eksik olabilir."
        ),
        "source_note": (
            "Veriler Google Ads API'den senkronize edilen yerel kopyadan hesaplanmıştır. "
            "Oranlar toplamlardan hesaplanır."
        ),
        "summary": "Özet",
        "metric": "Metrik",
        "current": "Bu dönem",
        "prev": "Önceki dönem",
        "change": "Değişim",
        "impressions": "Gösterim",
        "clicks": "Tıklama",
        "ctr": "TO",
        "cost": "Maliyet",
        "avg_cpc": "Ort. TBM",
        "conversions": "Dönüşüm",
        "conv_rate": "Dönüşüm oranı",
        "cpa": "Dönüşüm başı maliyet",
        "conv_value": "Dönüşüm değeri",
        "roas": "ROAS",
        "campaigns": "Kampanyalar",
        "campaign": "Kampanya",
        "status": "Durum",
        "ad_group": "Reklam grubu",
        "keywords": "En çok harcayan anahtar kelimeler",
        "keyword": "Anahtar kelime",
        "match_type": "Eşleme",
        "search_terms": "En çok harcayan arama terimleri",
        "search_term": "Arama terimi",
        "audit": "Hesap denetimi",
        "health": "Sağlık puanı",
        "no_score": "Puanlanmadı (yetersiz veri)",
        "audit_period": "Denetim dönemi",
        "severity": "Şiddet",
        "finding": "Bulgu",
        "entity": "Öğe",
        "count": "Adet",
        "no_audit": "Bu hesap için denetim yok.",
        "website": "Web sitesi denetimi",
        "no_website": "Web sitesi denetimi yok.",
        "meta": "Meta Ads",
        "total": "Toplam",
        "meta_signals": "Meta Ads sinyalleri",
        "objective": "Amaç",
        "spend": "Harcama",
        "synced_range": "Senkronize edilen dönem",
        "meta_note": (
            "Meta Marketing API'den okunan yerel kopya; tutarlar bu hesabın para biriminde, "
            "Google Ads rakamlarıyla toplanmaz."
        ),
        "url": "Adres",
        "rule": "Kural",
        "none": "Yok",
        "sheet_summary": "Özet",
        "sheet_campaigns": "Kampanyalar",
        "sheet_keywords": "Anahtar kelimeler",
        "sheet_terms": "Arama terimleri",
        "sheet_audit": "Denetim",
        "sheet_website": "Web sitesi",
        "page": "Sayfa",
    },
    "en": {
        "title": "Google Ads performance report",
        "client": "Client",
        "account": "Google Ads account",
        "currency": "Currency",
        "period": "Period",
        "previous": "Previous period",
        "generated": "Generated",
        "synced": "Last synced day",
        "coverage_incomplete": (
            "Warning: part of the selected period is not synced; figures may be incomplete."
        ),
        "source_note": (
            "Figures are computed from the local copy synced from the Google Ads API. "
            "Ratios are computed from totals."
        ),
        "summary": "Summary",
        "metric": "Metric",
        "current": "This period",
        "prev": "Previous period",
        "change": "Change",
        "impressions": "Impressions",
        "clicks": "Clicks",
        "ctr": "CTR",
        "cost": "Cost",
        "avg_cpc": "Avg. CPC",
        "conversions": "Conversions",
        "conv_rate": "Conversion rate",
        "cpa": "Cost / conversion",
        "conv_value": "Conversion value",
        "roas": "ROAS",
        "campaigns": "Campaigns",
        "campaign": "Campaign",
        "status": "Status",
        "ad_group": "Ad group",
        "keywords": "Top keywords by cost",
        "keyword": "Keyword",
        "match_type": "Match type",
        "search_terms": "Top search terms by cost",
        "search_term": "Search term",
        "audit": "Account audit",
        "health": "Health score",
        "no_score": "Not scored (insufficient data)",
        "audit_period": "Audit period",
        "severity": "Severity",
        "finding": "Finding",
        "entity": "Item",
        "count": "Count",
        "no_audit": "No audit for this account.",
        "website": "Website audit",
        "no_website": "No website audit.",
        "meta": "Meta Ads",
        "total": "Total",
        "meta_signals": "Meta Ads signals",
        "objective": "Objective",
        "spend": "Spend",
        "synced_range": "Synced period",
        "meta_note": (
            "Local copy read from the Meta Marketing API; amounts are in this account's "
            "currency and are not added to Google Ads figures."
        ),
        "url": "Address",
        "rule": "Rule",
        "none": "None",
        "sheet_summary": "Summary",
        "sheet_campaigns": "Campaigns",
        "sheet_keywords": "Keywords",
        "sheet_terms": "Search terms",
        "sheet_audit": "Audit",
        "sheet_website": "Website",
        "page": "Page",
    },
}


@cache
def _catalog() -> dict[str, Any]:
    data: dict[str, Any] = json.loads(
        (Path(__file__).parent / "rule_titles.json").read_text(encoding="utf-8")
    )
    return data


def label(lang: Language, key: str) -> str:
    return LABELS[lang][key]


def rule_title(lang: Language, rule_id: str) -> str:
    return str(_catalog()[lang]["rules"].get(rule_id, rule_id))


def severity(lang: Language, value: str) -> str:
    return str(_catalog()[lang]["severity"].get(value, value))
