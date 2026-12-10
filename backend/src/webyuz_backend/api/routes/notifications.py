from __future__ import annotations

from fastapi import APIRouter
from pydantic import BaseModel

from webyuz_backend.api.deps import SessionDep
from webyuz_backend.schemas.sync import MarkReadRequest, NotificationOut, NotificationsOut
from webyuz_backend.services.notifications import list_notifications, mark_read

router = APIRouter(tags=["notifications"])


class MarkReadOut(BaseModel):
    marked: int


@router.get("/notifications", response_model=NotificationsOut)
def get_notifications(session: SessionDep) -> NotificationsOut:
    items = list_notifications(session)
    return NotificationsOut(
        unread=sum(1 for n in items if not n.read),
        items=[
            NotificationOut(
                key=n.key,
                kind=n.kind,
                severity=n.severity,
                params=n.params,
                entity_type=n.entity_type,
                entity_id=n.entity_id,
                since=n.since,
                read=n.read,
            )
            for n in items
        ],
    )


@router.post("/notifications/read", response_model=MarkReadOut)
def read_notifications(body: MarkReadRequest, session: SessionDep) -> MarkReadOut:
    return MarkReadOut(marked=mark_read(session, body.keys))
