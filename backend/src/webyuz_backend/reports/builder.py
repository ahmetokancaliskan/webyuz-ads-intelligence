"""Collects a client's report data (Phase 6, ADR-025) from the local database only:
no Google API calls. One Ads account per report, so one currency: amounts are
never summed across currencies."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from functools import partial
from typing import Any, Literal

from sqlalchemy import select
from sqlalchemy.orm import Session

from webyuz_backend.db.base import utcnow
from webyuz_backend.db.models import (
    AuditFinding,
    AuditRun,
    Client,
    FindingState,
    GoogleAdsAccount,
    MetaAdAccount,
    SiteAudit,
)
from webyuz_backend.reports.texts import Language, label, rule_title, severity
from webyuz_backend.services.errors import NotFoundError, ServiceError
from webyuz_backend.services.meta_ads import MetaAdsService
from webyuz_backend.services.reports import (
    Totals,
    campaign_report,
    keyword_report,
    search_term_report,
)

Kind = Literal["text", "int", "money", "pct", "num", "ratio", "change"]
SEVERITY_ORDER = ["critical", "high", "medium", "low", "info"]
TOP_ROWS = 25
TOP_FINDINGS = 25


@dataclass(slots=True)
class Column:
    label: str
    kind: Kind = "text"


@dataclass(slots=True)
class Table:
    title: str
    sheet: str
    columns: list[Column]
    rows: list[list[Any]] = field(default_factory=list)
    note: str | None = None
    # Money columns of this table use this currency instead of the report's (Meta, ADR-031).
    currency: str | None = None


@dataclass(slots=True)
class ReportData:
    language: Language
    title: str
    client_name: str
    account_label: str
    currency: str
    date_from: date
    date_to: date
    previous_from: date
    previous_to: date
    generated_at: datetime
    synced_to: date | None
    coverage_complete: bool
    meta: list[tuple[str, str]]
    notes: list[str]
    tables: list[Table]


def _money(micros: int | None) -> float | None:
    return None if micros is None else micros / 1_000_000


def _change(cur: float | None, prev: float | None) -> float | None:
    if cur is None or prev is None or prev == 0:
        return None
    return (cur - prev) / abs(prev)


def _metric_rows(lang: Language, cur: Totals, prev: Totals) -> list[list[Any]]:
    def row(key: str, kind: Kind, a: float | None, b: float | None) -> list[Any]:
        return [label(lang, key), kind, a, b, _change(a, b)]

    return [
        row("impressions", "int", cur.impressions, prev.impressions),
        row("clicks", "int", cur.clicks, prev.clicks),
        row("ctr", "pct", cur.ctr, prev.ctr),
        row("cost", "money", _money(cur.cost_micros), _money(prev.cost_micros)),
        row("avg_cpc", "money", _money(cur.average_cpc_micros), _money(prev.average_cpc_micros)),
        row("conversions", "num", cur.conversions, prev.conversions),
        row("conv_rate", "pct", cur.conversion_rate, prev.conversion_rate),
        row(
            "cpa",
            "money",
            _money(cur.cost_per_conversion_micros),
            _money(prev.cost_per_conversion_micros),
        ),
        row(
            "conv_value",
            "money",
            _money(cur.conversions_value_micros),
            _money(prev.conversions_value_micros),
        ),
        row("roas", "ratio", cur.roas, prev.roas),
    ]


def build_report(
    session: Session, client_id: str, date_from: date, date_to: date, lang: Language
) -> ReportData:
    client = session.get(Client, client_id)
    if client is None:
        raise NotFoundError("Müşteri bulunamadı.", code="client_not_found")
    account_id = client.profile.ads_account_id if client.profile else None
    account = session.get(GoogleAdsAccount, account_id) if account_id else None
    if account is None:
        raise ServiceError("Müşteriye bağlı Google Ads hesabı yok.", code="no_ads_account")
    if account.is_manager:
        raise ServiceError("Yönetici (MCC) hesabı raporlanmaz.", code="manager_account")
    lbl = partial(label, lang)
    cr = campaign_report(session, account.id, date_from, date_to)
    currency = account.currency_code or "—"
    cid = account.customer_id
    account_label = f"{account.descriptive_name or ''} ({cid[:3]}-{cid[3:6]}-{cid[6:]})".strip()

    tables: list[Table] = []
    summary = Table(
        lbl("summary"),
        lbl("sheet_summary"),
        [
            Column(lbl("metric")),
            Column(lbl("current")),
            Column(lbl("prev")),
            Column(lbl("change"), "change"),
        ],
    )
    for name, kind, a, b, ch in _metric_rows(lang, cr.totals, cr.previous_totals):
        summary.rows.append([name, (kind, a), (kind, b), ch])
    tables.append(summary)

    camp = Table(
        lbl("campaigns"),
        lbl("sheet_campaigns"),
        [
            Column(lbl("campaign")),
            Column(lbl("status")),
            Column(lbl("impressions"), "int"),
            Column(lbl("clicks"), "int"),
            Column(lbl("ctr"), "pct"),
            Column(lbl("cost"), "money"),
            Column(lbl("avg_cpc"), "money"),
            Column(lbl("conversions"), "num"),
            Column(lbl("cpa"), "money"),
            Column(lbl("conv_value"), "money"),
            Column(lbl("roas"), "ratio"),
        ],
    )
    for r in cr.rows:
        t = r.totals
        if not (t.impressions or t.clicks or t.cost_micros) and (
            r.campaign is None or r.campaign.status != "ENABLED"
        ):
            continue  # paused/removed and idle in the period
        camp.rows.append(
            [
                r.campaign.name if r.campaign else r.campaign_id,
                r.campaign.status if r.campaign else "—",
                t.impressions,
                t.clicks,
                t.ctr,
                _money(t.cost_micros),
                _money(t.average_cpc_micros),
                t.conversions,
                _money(t.cost_per_conversion_micros),
                _money(t.conversions_value_micros),
                t.roas,
            ]
        )
    tables.append(camp)

    _, kws = keyword_report(session, account.id, date_from, date_to)
    kw = Table(
        lbl("keywords"),
        lbl("sheet_keywords"),
        [
            Column(lbl("keyword")),
            Column(lbl("match_type")),
            Column(lbl("campaign")),
            Column(lbl("clicks"), "int"),
            Column(lbl("cost"), "money"),
            Column(lbl("conversions"), "num"),
            Column(lbl("cpa"), "money"),
        ],
    )
    for k in [k for k in kws if k.totals.cost_micros or k.totals.clicks][:TOP_ROWS]:
        kw.rows.append(
            [
                k.keyword.text if k.keyword else k.criterion_id,
                k.keyword.match_type if k.keyword else "—",
                k.campaign_name or "—",
                k.totals.clicks,
                _money(k.totals.cost_micros),
                k.totals.conversions,
                _money(k.totals.cost_per_conversion_micros),
            ]
        )
    tables.append(kw)

    _, terms, _n = search_term_report(session, account.id, date_from, date_to, limit=TOP_ROWS)
    st = Table(
        lbl("search_terms"),
        lbl("sheet_terms"),
        [
            Column(lbl("search_term")),
            Column(lbl("campaign")),
            Column(lbl("clicks"), "int"),
            Column(lbl("cost"), "money"),
            Column(lbl("conversions"), "num"),
        ],
    )
    for s in terms:
        st.rows.append(
            [
                s.search_term,
                s.campaign_name or "—",
                s.totals.clicks,
                _money(s.totals.cost_micros),
                s.totals.conversions,
            ]
        )
    tables.append(st)
    tables.append(_audit_table(session, account.id, lang))
    tables.append(_website_table(session, client.id, lang))
    tables.extend(_meta_tables(session, client.id, date_from, date_to, lang))

    generated = utcnow()
    meta = [
        (lbl("client"), client.name),
        (lbl("account"), account_label),
        (lbl("currency"), currency),
        (lbl("period"), f"{date_from.isoformat()} – {date_to.isoformat()}"),
        (lbl("previous"), f"{cr.previous_from.isoformat()} – {cr.previous_to.isoformat()}"),
        (lbl("synced"), cr.synced_to.isoformat() if cr.synced_to else "—"),
        (lbl("generated"), generated.strftime("%Y-%m-%d %H:%M UTC")),
    ]
    notes = [lbl("source_note")]
    if not cr.coverage_complete:
        notes.insert(0, lbl("coverage_incomplete"))
    return ReportData(
        language=lang,
        title=lbl("title"),
        client_name=client.name,
        account_label=account_label,
        currency=currency,
        date_from=date_from,
        date_to=date_to,
        previous_from=cr.previous_from,
        previous_to=cr.previous_to,
        generated_at=generated,
        synced_to=cr.synced_to,
        coverage_complete=cr.coverage_complete,
        meta=meta,
        notes=notes,
        tables=tables,
    )


def _audit_table(session: Session, account_id: str, lang: Language) -> Table:
    lbl = partial(label, lang)
    table = Table(
        lbl("audit"),
        lbl("sheet_audit"),
        [
            Column(lbl("severity")),
            Column(lbl("rule")),
            Column(lbl("finding")),
            Column(lbl("entity")),
        ],
    )
    run = session.scalar(
        select(AuditRun)
        .where(AuditRun.ads_account_id == account_id, AuditRun.finished_at.is_not(None))
        .order_by(AuditRun.started_at.desc())
        .limit(1)
    )
    if run is None:
        table.note = lbl("no_audit")
        return table
    now = utcnow()
    hidden = {
        s.fingerprint
        for s in session.scalars(
            select(FindingState).where(FindingState.ads_account_id == account_id)
        )
        if s.status == "rejected"
        or (
            s.status == "snoozed"
            and s.snooze_until
            and s.snooze_until.replace(tzinfo=now.tzinfo) > now
        )
    }
    findings = [
        f
        for f in session.scalars(select(AuditFinding).where(AuditFinding.run_id == run.id))
        if f.fingerprint not in hidden
    ]
    findings.sort(key=lambda f: (SEVERITY_ORDER.index(f.severity), f.rule_id, f.entity_label))
    score = str(run.health_score) if run.health_score is not None else lbl("no_score")
    table.note = (
        f"{lbl('health')}: {score} · {lbl('audit_period')}: "
        f"{run.date_from.isoformat()} – {run.date_to.isoformat()} · "
        f"{len(findings)} {lbl('finding').lower()}"
    )
    for f in findings[:TOP_FINDINGS]:
        table.rows.append(
            [severity(lang, f.severity), f.rule_id, rule_title(lang, f.rule_id), f.entity_label]
        )
    return table


def _website_table(session: Session, client_id: str, lang: Language) -> Table:
    lbl = partial(label, lang)
    table = Table(
        lbl("website"),
        lbl("sheet_website"),
        [Column(lbl("severity")), Column(lbl("rule")), Column(lbl("finding")), Column(lbl("url"))],
    )
    audit = session.scalar(
        select(SiteAudit)
        .where(SiteAudit.client_id == client_id, SiteAudit.status == "succeeded")
        .order_by(SiteAudit.created_at.desc())
        .limit(1)
    )
    if audit is None:
        table.note = lbl("no_website")
        return table
    finished = audit.finished_at.strftime("%Y-%m-%d") if audit.finished_at else "—"
    table.note = f"{finished} · {len(audit.pages)} {lbl('url').lower()}"
    for f in (audit.findings or [])[:TOP_FINDINGS]:
        table.rows.append(
            [
                severity(lang, str(f.get("severity", ""))),
                str(f.get("rule_id", "")),
                rule_title(lang, str(f.get("rule_id", ""))),
                str(f.get("url", "")),
            ]
        )
    return table


def _meta_tables(
    session: Session, client_id: str, date_from: date, date_to: date, lang: Language
) -> list[Table]:
    """One table per Meta ad account linked to the client, in that account's currency."""
    lbl = partial(label, lang)
    accounts = session.scalars(
        select(MetaAdAccount)
        .where(MetaAdAccount.client_id == client_id)
        .order_by(MetaAdAccount.name, MetaAdAccount.id)
    ).all()
    svc = MetaAdsService(session, None, "")
    tables: list[Table] = []
    for account in accounts:
        r = svc.report(account.id, date_from, date_to)
        currency = account.currency_code or "—"
        name = account.name or account.account_id
        table = Table(
            f"{lbl('meta')}: {name} ({currency})",
            f"Meta {account.account_id}"[:31],
            [
                Column(lbl("campaign")),
                Column(lbl("status")),
                Column(lbl("objective")),
                Column(lbl("impressions"), "int"),
                Column(lbl("clicks"), "int"),
                Column(lbl("ctr"), "pct"),
                Column(lbl("spend"), "money"),
                Column(lbl("avg_cpc"), "money"),
            ],
            currency=currency,
        )
        synced = (
            f"{account.synced_from.isoformat()} – {account.synced_to.isoformat()}"
            if account.synced_from and account.synced_to
            else "—"
        )
        notes = [f"{lbl('synced_range')}: {synced}", lbl("meta_note")]
        if not r.coverage_complete:
            notes.insert(0, lbl("coverage_incomplete"))
        table.note = " · ".join(notes)
        t = r.totals
        if t.impressions or t.clicks or t.spend_micros:
            table.rows.append(
                [
                    lbl("total"),
                    "—",
                    "—",
                    t.impressions,
                    t.clicks,
                    t.clicks / t.impressions if t.impressions else None,
                    _money(t.spend_micros),
                    _money(t.spend_micros // t.clicks) if t.clicks else None,
                ]
            )
        for c in r.campaigns:
            ct = c.totals
            if not (ct.impressions or ct.clicks or ct.spend_micros):
                continue
            table.rows.append(
                [
                    (c.campaign.name if c.campaign else None) or c.campaign_id,
                    (c.campaign.effective_status if c.campaign else None) or "—",
                    (c.campaign.objective if c.campaign else None) or "—",
                    ct.impressions,
                    ct.clicks,
                    ct.clicks / ct.impressions if ct.impressions else None,
                    _money(ct.spend_micros),
                    _money(ct.spend_micros // ct.clicks) if ct.clicks else None,
                ]
            )
            if len(table.rows) > TOP_ROWS:
                break
        tables.append(table)
        if r.signals:
            names = {c.campaign_id: (c.campaign.name if c.campaign else None) for c in r.campaigns}
            sig = Table(
                f"{lbl('meta_signals')}: {name}",
                f"Meta sinyal {account.account_id}"[:31],
                [
                    Column(lbl("severity")),
                    Column(lbl("rule")),
                    Column(lbl("finding")),
                    Column(lbl("entity")),
                ],
            )
            for s in r.signals:
                entity = (names.get(s.campaign_id) or s.campaign_id) if s.campaign_id else name
                sig.rows.append(
                    [severity(lang, s.severity), s.code, rule_title(lang, s.code), entity]
                )
            tables.append(sig)
    return tables
