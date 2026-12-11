from __future__ import annotations

from fastapi import APIRouter

from webyuz_backend.api.deps import SessionDep, StateDep
from webyuz_backend.schemas.ai import (
    AIAnalysisList,
    AIAnalysisOut,
    AIAnalyzeIn,
    AIPreview,
    AIStatus,
    ChatIn,
    ChatOut,
)
from webyuz_backend.services.ai import AIService

router = APIRouter(prefix="/ai", tags=["ai"])


def _svc(session: SessionDep, state: StateDep) -> AIService:
    return AIService(
        session, state.secret_store, state.settings.keyring_service, state.ai_provider_factory
    )


@router.get("/status", response_model=AIStatus)
def status(session: SessionDep, state: StateDep) -> AIStatus:
    return _svc(session, state).status()


@router.get("/preview/{account_id}", response_model=AIPreview)
def preview(account_id: str, session: SessionDep, state: StateDep) -> AIPreview:
    return _svc(session, state).preview(account_id)


@router.post("/analyses", response_model=AIAnalysisOut)
def analyze(body: AIAnalyzeIn, session: SessionDep, state: StateDep) -> AIAnalysisOut:
    return _svc(session, state).analyze(body.account_id)


@router.get("/analyses", response_model=AIAnalysisList)
def history(account_id: str, session: SessionDep, state: StateDep) -> AIAnalysisList:
    return AIAnalysisList(items=_svc(session, state).history(account_id))


@router.post("/chat", response_model=ChatOut)
def chat(body: ChatIn, session: SessionDep, state: StateDep) -> ChatOut:
    return _svc(session, state).chat(body.account_id, body.messages)
