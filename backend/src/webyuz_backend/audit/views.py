"""Read models for the audit API: one account's run, and open findings of every account."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from webyuz_backend.audit.engine import states_for
from webyuz_backend.audit.model import SEVERITY_ORDER
from webyuz_backend.db.models import AuditFinding, AuditRun, FindingState, GoogleAdsAccount
from webyuz_backend.schemas.audit import AuditRunOut, FindingOut, InboxItem, InboxOut

INBOX_LIMIT = 1000


def _sort_key(f: AuditFinding) -> tuple[int, int, str]:
    return SEVERITY_ORDER[f.severity], -(f.impact_high_micros or 0), f.rule_id


def _finding_out(f: AuditFinding, states: Mapping[str, FindingState]) -> FindingOut:
    st = states.get(f.fingerprint)
    return FindingOut(
        fingerprint=f.fingerprint,
        rule_id=f.rule_id,
        rule_version=f.rule_version,
        category=f.category,
        severity=f.severity,
        confidence=f.confidence,
        entity_type=f.entity_type,
        entity_id=f.entity_id,
        entity_label=f.entity_label,
        evidence=f.evidence,
        impact_low_micros=f.impact_low_micros,
        impact_high_micros=f.impact_high_micros,
        state=st.status if st else None,
        snooze_until=st.snooze_until if st else None,
    )


def run_out(session: Session, run: AuditRun) -> AuditRunOut:
    account = session.get(GoogleAdsAccount, run.ads_account_id)
    states = states_for(session, run.ads_account_id)
    findings = session.scalars(select(AuditFinding).where(AuditFinding.run_id == run.id)).all()
    return AuditRunOut(
        id=run.id,
        account_id=run.ads_account_id,
        currency_code=account.currency_code if account else None,
        started_at=run.started_at,
        date_from=run.date_from,
        date_to=run.date_to,
        rule_set_version=run.rule_set_version,
        health_score=run.health_score,
        coverage=run.coverage,
        category_scores=run.category_scores,
        skipped_rules=run.skipped_rules,
        rules_run=run.rules_run,
        findings=[_finding_out(f, states) for f in sorted(findings, key=_sort_key)],
    )


def inbox(session: Session, status: str, now: datetime | None = None) -> InboxOut:
    """Findings of each account's latest audit, filtered by decision state
    (``open`` = no active decision). Money stays in each account's currency."""
    newest = (
        select(AuditRun.ads_account_id, func.max(AuditRun.started_at).label("at"))
        .group_by(AuditRun.ads_account_id)
        .subquery()
    )
    runs = session.scalars(
        select(AuditRun).join(
            newest,
            (AuditRun.ads_account_id == newest.c.ads_account_id)
            & (AuditRun.started_at == newest.c.at),
        )
    ).all()
    items: list[tuple[AuditFinding, InboxItem]] = []
    accounts_audited = 0
    for run in runs:
        account = session.get(GoogleAdsAccount, run.ads_account_id)
        if account is None:
            continue
        accounts_audited += 1
        states = states_for(session, account.id, now)
        for f in session.scalars(select(AuditFinding).where(AuditFinding.run_id == run.id)):
            out = _finding_out(f, states)
            if (status == "open" and out.state is not None) or (
                status not in ("open", "all") and out.state != status
            ):
                continue
            items.append(
                (
                    f,
                    InboxItem(
                        account_id=account.id,
                        account_name=account.descriptive_name,
                        customer_id=account.customer_id,
                        currency_code=account.currency_code,
                        audited_at=run.started_at,
                        finding=out,
                    ),
                )
            )
    items.sort(key=lambda x: _sort_key(x[0]))
    return InboxOut(
        accounts_audited=accounts_audited,
        total=len(items),
        items=[i for _f, i in items[:INBOX_LIMIT]],
    )
