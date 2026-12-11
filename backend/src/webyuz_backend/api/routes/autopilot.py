"""Autopilot status and a manual run (Phase 8, ADR-029)."""

from __future__ import annotations

from datetime import UTC, datetime

from fastapi import APIRouter
from sqlalchemy import select

from webyuz_backend.api.deps import SessionDep, StateDep
from webyuz_backend.db.models import GoogleAdsAccount
from webyuz_backend.schemas.autopilot import (
    AutopilotAccountOut,
    AutopilotCandidateOut,
    AutopilotRunAccountOut,
    AutopilotRunOut,
    AutopilotStatusOut,
)
from webyuz_backend.schemas.settings import OperatingMode
from webyuz_backend.services.autopilot import (
    MAX_DATA_AGE,
    MIN_CONFIDENCE,
    candidates,
    used_last_24h,
)
from webyuz_backend.services.errors import ConflictError
from webyuz_backend.services.settings import load_settings

router = APIRouter(prefix="/autopilot", tags=["autopilot"])
PREVIEW_LIMIT = 20


def _aware(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


@router.get("", response_model=AutopilotStatusOut)
def status(session: SessionDep) -> AutopilotStatusOut:
    settings = load_settings(session)
    now = datetime.now(UTC)
    accounts: list[AutopilotAccountOut] = []
    for a in session.scalars(
        select(GoogleAdsAccount)
        .where(GoogleAdsAccount.is_manager.is_(False))
        .order_by(GoogleAdsAccount.descriptive_name)
    ):
        fresh = a.last_synced_at is not None and now - _aware(a.last_synced_at) <= MAX_DATA_AGE
        preview = candidates(session, settings, a, now) if settings.autopilot_rules else []
        accounts.append(
            AutopilotAccountOut(
                account_id=a.id,
                customer_id=a.customer_id,
                account_name=a.descriptive_name,
                currency_code=a.currency_code,
                enrolled=a.id in settings.autopilot_account_ids,
                used_24h=used_last_24h(session, a.id, now),
                last_synced_at=a.last_synced_at,
                data_fresh=fresh,
                candidates=[
                    AutopilotCandidateOut(
                        fingerprint=f.fingerprint,
                        rule_id=f.rule_id,
                        entity_label=f.entity_label,
                        confidence=f.confidence,
                        impact_high_micros=f.impact_high_micros,
                    )
                    for f in preview[:PREVIEW_LIMIT]
                ],
            )
        )
    return AutopilotStatusOut(
        active=settings.operating_mode is OperatingMode.AUTOPILOT,
        rules=list(settings.autopilot_rules),
        daily_limit=settings.autopilot_daily_limit,
        min_confidence=MIN_CONFIDENCE,
        accounts=accounts,
    )


@router.post("/run", response_model=AutopilotRunOut)
def run_now(session: SessionDep, state: StateDep) -> AutopilotRunOut:
    if load_settings(session).operating_mode is not OperatingMode.AUTOPILOT:
        raise ConflictError("Otopilot modu kapalı.", code="autopilot_off")
    session.commit()  # the runner uses its own session
    outcomes = state.autopilot.tick()
    return AutopilotRunOut(
        accounts=[
            AutopilotRunAccountOut(
                account_id=o.account_id,
                applied=len(o.applied),
                stopped=o.stopped,
                skipped=o.skipped,
            )
            for o in outcomes
        ]
    )
