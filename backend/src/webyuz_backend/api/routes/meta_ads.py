"""Meta Ads, read-only (Phase 8, ADR-030)."""

from __future__ import annotations

from datetime import date
from typing import Literal, cast

from fastapi import APIRouter

from webyuz_backend.api.deps import SessionDep, StateDep
from webyuz_backend.db.models import MetaAdAccount
from webyuz_backend.integrations.meta_ads.client import API_VERSION
from webyuz_backend.schemas.meta_ads import (
    MetaAccountOut,
    MetaAccountPatch,
    MetaCampaignOut,
    MetaDayOut,
    MetaIdentityOut,
    MetaReportOut,
    MetaSignalOut,
    MetaStatusOut,
    MetaSyncIn,
    MetaTotalsOut,
)
from webyuz_backend.services.meta_ads import MetaAdsService, Totals, utc_now

router = APIRouter(prefix="/meta", tags=["meta-ads"])


def _service(session: SessionDep, state: StateDep) -> MetaAdsService:
    return MetaAdsService(
        session, state.secret_store, state.settings.keyring_service, state.meta_gateway_factory
    )


def _totals(t: Totals) -> MetaTotalsOut:
    return MetaTotalsOut(
        impressions=t.impressions,
        clicks=t.clicks,
        spend_micros=t.spend_micros,
        ctr=t.clicks / t.impressions if t.impressions else None,
        cpc_micros=t.spend_micros // t.clicks if t.clicks else None,
        cpm_micros=t.spend_micros * 1000 // t.impressions if t.impressions else None,
    )


@router.get("/status", response_model=MetaStatusOut)
def status(session: SessionDep, state: StateDep) -> MetaStatusOut:
    svc = _service(session, state)
    accounts = svc.accounts()
    return MetaStatusOut(
        token_configured=svc.token_configured(),
        secure_store_available=state.secret_store is not None,
        api_version=API_VERSION,
        accounts=len(accounts),
        visible_accounts=sum(1 for a in accounts if a.visible),
    )


@router.post("/verify", response_model=MetaIdentityOut)
def verify(session: SessionDep, state: StateDep) -> MetaIdentityOut:
    identity = _service(session, state).verify()
    return MetaIdentityOut(id=identity.id, name=identity.name)


@router.get("/accounts", response_model=list[MetaAccountOut])
def accounts(session: SessionDep, state: StateDep) -> list[MetaAdAccount]:
    return _service(session, state).accounts()


@router.post("/accounts/discover", response_model=list[MetaAccountOut])
def discover(session: SessionDep, state: StateDep) -> list[MetaAdAccount]:
    return _service(session, state).discover(utc_now())


@router.patch("/accounts/{account_id}", response_model=MetaAccountOut)
def patch_account(
    account_id: str, body: MetaAccountPatch, session: SessionDep, state: StateDep
) -> MetaAdAccount:
    return _service(session, state).set_client(account_id, body.client_id)


@router.post("/accounts/{account_id}/sync", response_model=MetaAccountOut)
def sync(account_id: str, body: MetaSyncIn, session: SessionDep, state: StateDep) -> MetaAdAccount:
    return _service(session, state).sync(account_id, body.days, utc_now())


@router.get("/accounts/{account_id}/report", response_model=MetaReportOut)
def report(
    account_id: str, date_from: date, date_to: date, session: SessionDep, state: StateDep
) -> MetaReportOut:
    r = _service(session, state).report(account_id, date_from, date_to)
    return MetaReportOut(
        account=MetaAccountOut.model_validate(r.account),
        date_from=r.date_from,
        date_to=r.date_to,
        coverage_complete=r.coverage_complete,
        totals=_totals(r.totals),
        days=[MetaDayOut(date=d, **_totals(t).model_dump()) for d, t in r.days],
        campaigns=[
            MetaCampaignOut(
                campaign_id=c.campaign_id,
                name=c.campaign.name if c.campaign else None,
                status=c.campaign.status if c.campaign else None,
                effective_status=c.campaign.effective_status if c.campaign else None,
                objective=c.campaign.objective if c.campaign else None,
                daily_budget_micros=c.campaign.daily_budget_micros if c.campaign else None,
                lifetime_budget_micros=c.campaign.lifetime_budget_micros if c.campaign else None,
                **_totals(c.totals).model_dump(),
            )
            for c in r.campaigns
        ],
        signals=[
            MetaSignalOut(
                code=s.code,
                severity=cast(Literal["high", "medium", "info"], s.severity),
                campaign_id=s.campaign_id,
                values=dict(s.values),
            )
            for s in r.signals
        ],
    )
