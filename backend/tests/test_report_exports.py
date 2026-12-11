"""Phase 6: client report exports (ADR-025): CSV, Excel, PDF in Turkish and English,
from local data only."""

from __future__ import annotations

import csv
import io
import json
from datetime import timedelta
from pathlib import Path
from typing import Any

from openpyxl import load_workbook

import webyuz_backend.audit.rules  # noqa: F401  (registers the audit rules)
from tests.google_harness import Harness
from tests.test_audit import synced
from tests.test_sync import TODAY, camp, sync_tree
from webyuz_backend.audit.model import REGISTRY
from webyuz_backend.reports.render import fmt
from webyuz_backend.webaudit.rules import RULE_IDS


def client_with_report_data(h: Harness, tree: dict[str, Any] | None = None) -> str:
    acc = synced(h, tree or sync_tree())
    assert h.client.post("/api/v1/audit/run", json={"account_id": acc}).status_code == 200
    c = h.client.post(
        "/api/v1/clients", json={"name": "Gülüş Diş Kliniği", "profile": {"ads_account_id": acc}}
    ).json()
    return str(c["id"])


def export(h: Harness, client_id: str, fmt_: str, lang: str = "tr") -> dict[str, Any]:
    r = h.client.post(
        "/api/v1/report-exports",
        json={
            "client_id": client_id,
            "date_from": (TODAY - timedelta(days=6)).isoformat(),
            "date_to": TODAY.isoformat(),
            "language": lang,
            "format": fmt_,
        },
    )
    assert r.status_code == 201, r.text
    body: dict[str, Any] = r.json()
    return body


def download(h: Harness, report_id: str) -> tuple[bytes, str, str]:
    r = h.client.get(f"/api/v1/report-exports/{report_id}/file")
    assert r.status_code == 200, r.text
    return r.content, r.headers["content-type"], r.headers["content-disposition"]


def test_turkish_csv_uses_semicolons_decimal_commas_and_bom(h: Harness) -> None:
    cid = client_with_report_data(h)
    rep = export(h, cid, "csv")
    assert rep["file_name"].startswith("WebYuz_gulus-dis-klinigi_")
    content, ctype, disp = download(h, rep["id"])
    assert ctype.startswith("text/csv")
    assert "attachment" in disp
    assert content.startswith("﻿".encode())
    text = content.decode("utf-8-sig")
    rows = list(csv.reader(io.StringIO(text), delimiter=";"))
    assert rows[0] == ["Google Ads performans raporu"]
    assert ["Para birimi", "TRY"] in rows
    camp_row = next(r for r in rows if r and r[0] == "Diş Implant Arama")
    # 1500 impressions, 75 clicks, 375,50 cost over the last 7 days
    assert camp_row[2:4] == ["1500", "75"]
    assert camp_row[5] == "375,50"
    assert camp_row[4] == "5,00%"


def test_excel_has_one_sheet_per_section_and_real_numbers(h: Harness) -> None:
    cid = client_with_report_data(h)
    content, ctype, _ = download(h, export(h, cid, "xlsx", "en")["id"])
    assert "spreadsheetml" in ctype
    wb = load_workbook(io.BytesIO(content))
    assert wb.sheetnames == [
        "Summary",
        "Campaigns",
        "Keywords",
        "Search terms",
        "Audit",
        "Website",
    ]
    ws = wb["Campaigns"]
    values = [[c.value for c in row] for row in ws.iter_rows()]
    row = next(r for r in values if r[0] == "Diş Implant Arama")
    assert row[5] == 375.5
    assert ws.cell(row=values.index(row) + 1, column=6).number_format == '#,##0.00 "TRY"'
    assert wb["Website"]["A2"].value == "No website audit."


def test_pdf_embeds_a_turkish_font(h: Harness) -> None:
    cid = client_with_report_data(h)
    content, ctype, _ = download(h, export(h, cid, "pdf")["id"])
    assert ctype == "application/pdf"
    assert content.startswith(b"%PDF-")
    assert b"DejaVu" in content
    assert len(content) > 5_000


def test_formula_like_names_are_neutralised(h: Harness) -> None:
    tree = sync_tree()
    tree["campaigns"]["2222222222"][0] = camp("11", '=HYPERLINK("http://x","y")')
    cid = client_with_report_data(h, tree)
    text = download(h, export(h, cid, "csv")["id"])[0].decode("utf-8-sig")
    assert '\'=HYPERLINK(""http://x"",""y"")' in text
    wb = load_workbook(io.BytesIO(download(h, export(h, cid, "xlsx")["id"])[0]))
    assert any(
        c.value == '\'=HYPERLINK("http://x","y")'
        for row in wb["Kampanyalar"].iter_rows()
        for c in row
    )


def test_report_needs_a_linked_ads_account(h: Harness) -> None:
    c = h.client.post("/api/v1/clients", json={"name": "Hesapsız"}).json()
    r = h.client.post(
        "/api/v1/report-exports",
        json={"client_id": c["id"], "date_from": "2026-12-01", "date_to": "2026-12-07"},
    )
    assert r.status_code == 400
    assert r.json()["error"]["code"] == "no_ads_account"


def test_list_download_and_delete(h: Harness, tmp_path: Path) -> None:
    cid = client_with_report_data(h)
    rep = export(h, cid, "pdf")
    listed = h.client.get(f"/api/v1/report-exports?client_id={cid}").json()
    assert [x["id"] for x in listed] == [rep["id"]]
    assert h.client.delete(f"/api/v1/report-exports/{rep['id']}").status_code == 204
    assert h.client.get(f"/api/v1/report-exports/{rep['id']}/file").status_code == 404
    assert not list((h.settings.data_dir / "reports").glob(f"{rep['id']}*"))
    assert h.client.get("/api/v1/report-exports/../../webyuz.db/file").status_code == 404


def test_rule_titles_cover_every_rule() -> None:
    data = json.loads(
        (Path(__file__).parents[1] / "src/webyuz_backend/reports/rule_titles.json").read_text(
            encoding="utf-8"
        )
    )
    ids = set(REGISTRY) | set(RULE_IDS) | {f"MSR-00{i}" for i in range(1, 8)}
    for lang in ("tr", "en"):
        assert ids <= set(data[lang]["rules"]), ids - set(data[lang]["rules"])


def test_number_formats() -> None:
    assert fmt(1234.5, "money", "tr", "TRY") == "1.234,50 TRY"
    assert fmt(1234.5, "money", "en", "USD") == "1,234.50 USD"
    assert fmt(0.0512, "pct", "tr", "TRY") == "5,12%"
    assert fmt(-0.25, "change", "en", "TRY") == "-25.0%"
    assert fmt(0.1, "change", "en", "TRY") == "+10.0%"
    assert fmt(None, "money", "tr", "TRY") == "—"


def _link_meta_account(h: Harness, client_id: str, status: int = 1) -> None:
    """Meta data as a sync would leave it (ADR-030/031), linked to the client."""
    from webyuz_backend.db.models import MetaAdAccount, MetaCampaign, MetaDailyMetric

    factory = h.client.app.state.webyuz.session_factory  # type: ignore[attr-defined]
    with factory() as s:
        s.add(
            MetaAdAccount(
                id="act_100",
                account_id="100",
                name="Gülüş Meta",
                currency_code="USD",
                account_status=status,
                client_id=client_id,
                visible=True,
                synced_from=TODAY - timedelta(days=29),
                synced_to=TODAY,
            )
        )
        s.add(
            MetaCampaign(
                meta_account_id="act_100",
                campaign_id="11",
                name="=cmd()",
                effective_status="ACTIVE",
                objective="OUTCOME_TRAFFIC",
            )
        )
        for d in range(7):
            day = TODAY - timedelta(days=d)
            s.add(
                MetaDailyMetric(
                    meta_account_id="act_100",
                    campaign_id="",
                    date=day,
                    impressions=1000,
                    clicks=20,
                    spend_micros=12_500_000,
                )
            )
            s.add(
                MetaDailyMetric(
                    meta_account_id="act_100",
                    campaign_id="11",
                    date=day,
                    impressions=1000,
                    clicks=20,
                    spend_micros=12_500_000,
                )
            )
        s.commit()


def test_meta_section_uses_the_meta_account_currency(h: Harness) -> None:
    cid = client_with_report_data(h)
    _link_meta_account(h, cid, status=9)
    wb = load_workbook(io.BytesIO(download(h, export(h, cid, "xlsx", "en")["id"])[0]))
    assert wb.sheetnames[-2:] == ["Meta 100", "Meta sinyal 100"]
    ws = wb["Meta 100"]
    assert ws["A1"].value == "Meta Ads: Gülüş Meta (USD)"
    values = [[c.value for c in row] for row in ws.iter_rows()]
    total = next(r for r in values if r[0] == "Total")
    assert total[3] == 7000
    assert total[6] == 87.5
    assert ws.cell(row=values.index(total) + 1, column=7).number_format == '#,##0.00 "USD"'
    # Google sheets keep the Google account currency.
    camp = wb["Campaigns"]
    assert any(c.number_format == '#,##0.00 "TRY"' for row in camp.iter_rows() for c in row)
    # Campaign names from Meta are neutralised like Google ones.
    assert any(r[0] == "'=cmd()" for r in values)
    signals = [[c.value for c in row] for row in wb["Meta sinyal 100"].iter_rows()]
    assert any(r[1] == "MA-001" and r[2] == "Ad account is not active" for r in signals)


def test_no_meta_section_without_a_linked_account(h: Harness) -> None:
    cid = client_with_report_data(h)
    wb = load_workbook(io.BytesIO(download(h, export(h, cid, "xlsx")["id"])[0]))
    assert not any(name.startswith("Meta") for name in wb.sheetnames)
    pdf = download(h, export(h, cid, "pdf")["id"])[0]
    assert pdf.startswith(b"%PDF-")
