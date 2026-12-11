"""CSV, Excel and PDF renderers for ``ReportData`` (Phase 6, ADR-025).

Turkish reports use Turkish number formats (1.234,56; CSV with ``;``), English
ones use 1,234.56. PDFs embed DejaVu Sans (Turkish glyphs; Bitstream Vera licence,
see fonts/LICENSE-DejaVu.txt). Text from the account (campaign names, search terms)
is escaped before it reaches the PDF markup and prefixed against spreadsheet
formula injection in CSV/Excel.
"""

from __future__ import annotations

import csv
import io
import re
from html import escape
from pathlib import Path
from typing import Any

from webyuz_backend.reports.builder import Kind, ReportData, Table
from webyuz_backend.reports.texts import label

FONT_DIR = Path(__file__).parent / "fonts"
_CURRENCY = re.compile(r"[A-Z]{3}")
_FORMULA_START = ("=", "+", "-", "@", "\t", "\r")


def _safe_text(v: str) -> str:
    """Neutralise spreadsheet formulas in user/account-provided text (CSV injection)."""
    return "'" + v if v.startswith(_FORMULA_START) else v


def _cell(cell: Any, kind: Kind) -> tuple[Kind, Any]:
    if isinstance(cell, tuple):
        return cell[0], cell[1]
    return kind, cell


def _num(v: float, decimals: int, lang: str) -> str:
    s = f"{v:,.{decimals}f}"
    if lang == "tr":
        s = s.replace(",", "\x00").replace(".", ",").replace("\x00", ".")
    return s


def fmt(value: Any, kind: Kind, lang: str, currency: str) -> str:
    if value is None:
        return "—"
    if kind == "text":
        return str(value)
    if kind == "int":
        return _num(float(value), 0, lang)
    if kind == "money":
        return f"{_num(float(value), 2, lang)} {currency}"
    if kind in ("pct", "change"):
        sign = "+" if kind == "change" and value > 0 else ""
        return f"{sign}{_num(float(value) * 100, 1 if kind == 'change' else 2, lang)}%"
    if kind == "ratio":
        return _num(float(value), 2, lang)
    return _num(float(value), 2, lang)


# ------------------------------------------------------------------ CSV
def _csv_value(value: Any, kind: Kind, lang: str) -> str:
    """Plain numbers (no grouping), decimal comma in Turkish."""
    if value is None:
        return ""
    if kind == "text":
        return _safe_text(str(value))
    if kind == "int":
        return str(int(value))
    s = f"{float(value) * 100:.2f}%" if kind in ("pct", "change") else f"{float(value):.2f}"
    return s.replace(".", ",") if lang == "tr" else s


def to_csv(data: ReportData) -> bytes:
    lang = data.language
    buf = io.StringIO()
    w = csv.writer(buf, delimiter=";" if lang == "tr" else ",", lineterminator="\r\n")
    w.writerow([_safe_text(data.title)])
    for k, v in data.meta:
        w.writerow([k, _safe_text(v)])
    for n in data.notes:
        w.writerow([n])
    for t in data.tables:
        w.writerow([])
        w.writerow([t.title])
        if t.note:
            w.writerow([_safe_text(t.note)])
        w.writerow([c.label for c in t.columns])
        for row in t.rows:
            out = []
            for cell, col in zip(row, t.columns, strict=True):
                kind, value = _cell(cell, col.kind)
                out.append(_csv_value(value, kind, lang))
            w.writerow(out)
    # BOM: Excel opens UTF-8 CSV with Turkish characters correctly.
    return ("\ufeff" + buf.getvalue()).encode("utf-8")


# ------------------------------------------------------------------ Excel
def to_xlsx(data: ReportData) -> bytes:
    from openpyxl import Workbook
    from openpyxl.styles import Font
    from openpyxl.utils import get_column_letter

    lang = data.language
    wb = Workbook()
    info = wb.active
    assert info is not None  # noqa: S101  # nosec B101 (new workbook)
    info.title = label(lang, "sheet_summary")[:31]
    info.append([data.title])
    info["A1"].font = Font(bold=True, size=14)
    for k, v in data.meta:
        info.append([k, _safe_text(v)])
    for n in data.notes:
        info.append([n])
    info.append([])
    money_fmt = f'#,##0.00 "{data.currency}"'
    formats: dict[Kind, str] = {
        "int": "#,##0",
        "money": money_fmt,
        "pct": "0.00%",
        "change": "+0.0%;-0.0%;0.0%",
        "num": "#,##0.00",
        "ratio": "0.00",
    }

    def write(ws: Any, t: Table) -> None:
        own = t.currency if t.currency and _CURRENCY.fullmatch(t.currency) else None
        fmts = {**formats, "money": f'#,##0.00 "{own}"'} if own else formats
        ws.append([t.title])
        ws.cell(row=ws.max_row, column=1).font = Font(bold=True, size=12)
        if t.note:
            ws.append([_safe_text(t.note)])
        ws.append([c.label for c in t.columns])
        header_row = ws.max_row
        for i in range(1, len(t.columns) + 1):
            ws.cell(row=header_row, column=i).font = Font(bold=True)
        for row in t.rows:
            values = []
            kinds = []
            for cell, col in zip(row, t.columns, strict=True):
                kind, value = _cell(cell, col.kind)
                kinds.append(kind)
                values.append(_safe_text(str(value)) if kind == "text" else value)
            ws.append(values)
            for i, kind in enumerate(kinds, start=1):
                if kind in fmts:
                    ws.cell(row=ws.max_row, column=i).number_format = fmts[kind]
        for i, col in enumerate(t.columns, start=1):
            width = max([len(col.label)] + [len(str(r[i - 1])) for r in t.rows[:200]] + [8])
            ws.column_dimensions[get_column_letter(i)].width = min(60, width + 2)

    write(info, data.tables[0])
    for t in data.tables[1:]:
        ws = wb.create_sheet(t.sheet[:31])
        write(ws, t)
        ws.freeze_panes = ws.cell(row=(4 if t.note else 3), column=1)
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


# ------------------------------------------------------------------ PDF
_FONTS_READY = False


def _register_fonts() -> None:
    global _FONTS_READY
    if _FONTS_READY:
        return
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont

    pdfmetrics.registerFont(TTFont("DejaVu", str(FONT_DIR / "DejaVuSans.ttf")))
    pdfmetrics.registerFont(TTFont("DejaVu-Bold", str(FONT_DIR / "DejaVuSans-Bold.ttf")))
    pdfmetrics.registerFontFamily("DejaVu", normal="DejaVu", bold="DejaVu-Bold")
    _FONTS_READY = True


def to_pdf(data: ReportData) -> bytes:
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.platypus import (
        Paragraph,
        SimpleDocTemplate,
        Spacer,
        TableStyle,
    )
    from reportlab.platypus import Table as PdfTable

    _register_fonts()
    lang = data.language
    base = ParagraphStyle("b", fontName="DejaVu", fontSize=8, leading=10)
    small = ParagraphStyle(
        "s", parent=base, fontSize=7, leading=9, textColor=colors.HexColor("#555555")
    )
    h1 = ParagraphStyle("h1", parent=base, fontName="DejaVu-Bold", fontSize=15, leading=19)
    h2 = ParagraphStyle(
        "h2", parent=base, fontName="DejaVu-Bold", fontSize=11, leading=14, spaceBefore=8
    )
    head = ParagraphStyle("hd", parent=base, fontName="DejaVu-Bold", fontSize=7.5, leading=9)
    num = ParagraphStyle("n", parent=base, alignment=2)

    def p(text: str, style: ParagraphStyle = base) -> Paragraph:
        return Paragraph(escape(text), style)

    story: list[Any] = [p(data.title, h1), Spacer(1, 3 * mm)]
    if data.meta:
        meta = PdfTable(
            [[p(k, head), p(v)] for k, v in data.meta],
            colWidths=[45 * mm, 150 * mm],
            hAlign="LEFT",
        )
        meta.setStyle(
            TableStyle(
                [("VALIGN", (0, 0), (-1, -1), "TOP"), ("BOTTOMPADDING", (0, 0), (-1, -1), 1)]
            )
        )
        story += [meta, Spacer(1, 2 * mm)]
    story += [p(n, small) for n in data.notes]

    width = landscape(A4)[0] - 24 * mm
    for t in data.tables:
        story.append(p(t.title, h2))
        if t.note:
            story.append(p(t.note, small))
        if not t.rows:
            if not t.note:
                story.append(p(label(lang, "none"), small))
            continue
        rows: list[list[Any]] = [[p(c.label, head) for c in t.columns]]
        for row in t.rows:
            cells = []
            for cell, col in zip(row, t.columns, strict=True):
                kind, value = _cell(cell, col.kind)
                text = fmt(value, kind, lang, t.currency or data.currency)
                cells.append(p(text, base if kind == "text" else num))
            rows.append(cells)
        text_cols = [i for i, c in enumerate(t.columns) if c.kind == "text"]
        numeric = len(t.columns) - len(text_cols)
        num_w = 24 * mm
        text_w = (width - numeric * num_w) / max(1, len(text_cols))
        widths = [text_w if c.kind == "text" else num_w for c in t.columns]
        table = PdfTable(rows, colWidths=widths, repeatRows=1, hAlign="LEFT")
        table.setStyle(
            TableStyle(
                [
                    ("LINEBELOW", (0, 0), (-1, 0), 0.6, colors.HexColor("#333333")),
                    ("LINEBELOW", (0, 1), (-1, -1), 0.25, colors.HexColor("#DDDDDD")),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("TOPPADDING", (0, 0), (-1, -1), 2),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
                ]
            )
        )
        story.append(table)

    def footer(canvas: Any, doc: Any) -> None:
        canvas.saveState()
        canvas.setFont("DejaVu", 7)
        canvas.setFillColor(colors.HexColor("#777777"))
        canvas.drawString(12 * mm, 8 * mm, f"{data.client_name} · {data.account_label}")
        canvas.drawRightString(
            landscape(A4)[0] - 12 * mm, 8 * mm, f"{label(lang, 'page')} {doc.page}"
        )
        canvas.restoreState()

    out = io.BytesIO()
    doc = SimpleDocTemplate(
        out,
        pagesize=landscape(A4),
        leftMargin=12 * mm,
        rightMargin=12 * mm,
        topMargin=12 * mm,
        bottomMargin=14 * mm,
        title=f"{data.title} – {data.client_name}",
        author="WebYüz Ads Intelligence",
        creator="WebYüz Ads Intelligence",
    )
    doc.build(story, onFirstPage=footer, onLaterPages=footer)
    return out.getvalue()


RENDERERS = {"csv": to_csv, "xlsx": to_xlsx, "pdf": to_pdf}
MEDIA_TYPES = {
    "csv": "text/csv; charset=utf-8",
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "pdf": "application/pdf",
}
