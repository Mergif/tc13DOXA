"""Proposed actions waiting for a human "yes". The agent can only PROPOSE: nothing reaches the backend until
POST /confirm/{id}. Kept server-side so a client cannot forge a plan; in memory until the backend persists it."""
import secrets
import threading
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any, Literal, Optional

TTL = timedelta(minutes=30)

Kind = Literal["schedule", "reschedule"]
Status = Literal["pending", "confirmed", "cancelled", "expired"]


@dataclass
class PendingAction:
    id: str
    kind: Kind
    user_id: str
    job_id: Optional[str]
    plan: list                                    # list[PlannedInterview]
    summary: str
    created: datetime
    meta: dict = field(default_factory=dict)      # e.g. the withdrawn evaluator for a reschedule
    status: Status = "pending"
    result: Any = None                            # stored on confirm: a second confirm returns it (idempotent)

    @property
    def expires(self) -> datetime:
        return self.created + TTL


class PendingError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status


class PendingStore:
    def __init__(self, clock=datetime.now):
        self._items: dict[str, PendingAction] = {}
        self._lock = threading.Lock()
        self._clock = clock

    def create(self, kind: Kind, user_id: str, job_id: Optional[str], plan: list, summary: str,
               meta: Optional[dict] = None) -> PendingAction:
        with self._lock:
            # a new proposal for the same job replaces the user's previous one (no stale plans lying around)
            for a in self._items.values():
                if a.status == "pending" and a.user_id == user_id and a.kind == kind and a.job_id == job_id:
                    a.status = "cancelled"
            action = PendingAction(f"PA-{secrets.token_hex(6)}", kind, user_id, job_id, plan, summary,
                                   self._clock(), meta or {})
            self._items[action.id] = action
            return action

    def get(self, action_id: str, user_id: str) -> PendingAction:
        action = self._items.get(action_id)
        if action is None or action.user_id != user_id:   # someone else's plan looks like a missing one
            raise PendingError(404, "unknown action")
        if action.status == "pending" and self._clock() > action.expires:
            action.status = "expired"
        return action

    def run_confirm(self, action_id: str, user_id: str, apply) -> PendingAction:
        """Apply once. Confirming again returns the first result; expired/cancelled actions are refused."""
        with self._lock:
            action = self.get(action_id, user_id)
            if action.status == "confirmed":
                return action
            if action.status != "pending":
                raise PendingError(409, f"action is {action.status}")
            action.result = apply(action)
            action.status = "confirmed"
            return action

    def cancel(self, action_id: str, user_id: str) -> PendingAction:
        with self._lock:
            action = self.get(action_id, user_id)
            if action.status == "confirmed":
                raise PendingError(409, "action is already confirmed")
            action.status = "cancelled"
            return action


_store = PendingStore()


def get_store() -> PendingStore:
    return _store


def reset_store(store: Optional[PendingStore] = None) -> None:
    global _store
    _store = store or PendingStore()
