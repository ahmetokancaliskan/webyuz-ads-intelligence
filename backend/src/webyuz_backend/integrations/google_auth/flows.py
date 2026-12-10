"""In-memory registry of running authorization flows (at most one at a time)."""

from __future__ import annotations

import secrets
import threading
from dataclasses import dataclass, field
from enum import StrEnum

from webyuz_backend.integrations.google_auth.loopback import LoopbackReceiver


class FlowStatus(StrEnum):
    PENDING = "pending"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


@dataclass(slots=True)
class AuthFlow:
    id: str
    receiver: LoopbackReceiver
    status: FlowStatus = FlowStatus.PENDING
    error_code: str | None = None
    connection_id: str | None = None
    lock: threading.Lock = field(default_factory=threading.Lock)

    def finish(
        self, status: FlowStatus, *, error_code: str | None = None, connection_id: str | None = None
    ) -> bool:
        """Set a terminal state once. Returns False if the flow was already finished."""
        with self.lock:
            if self.status is not FlowStatus.PENDING:
                return False
            self.status = status
            self.error_code = error_code
            self.connection_id = connection_id
        self.receiver.close()
        return True


class FlowRegistry:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._flows: dict[str, AuthFlow] = {}

    def create(self, receiver: LoopbackReceiver) -> AuthFlow:
        flow = AuthFlow(id=secrets.token_urlsafe(16), receiver=receiver)
        with self._lock:
            previous = list(self._flows.values())
            self._flows[flow.id] = flow
            if len(self._flows) > 20:
                for old in list(self._flows)[:-20]:
                    del self._flows[old]
        for f in previous:
            f.finish(FlowStatus.CANCELLED, error_code="superseded")
        return flow

    def get(self, flow_id: str) -> AuthFlow | None:
        with self._lock:
            return self._flows.get(flow_id)

    def cancel_all(self) -> None:
        with self._lock:
            flows = list(self._flows.values())
        for f in flows:
            f.finish(FlowStatus.CANCELLED, error_code="cancelled")
