"""Approval request."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Literal

# pending  - waiting for the administrator
# replied  - the administrator answered in free text, the agent has to read it
# approved / refused - final
RequestStatus = Literal["pending", "replied", "approved", "refused"]
Decision = Literal["approved", "refused"]
DecidedBy = Literal["administrator", "agent"]

FINAL_STATUSES = ("approved", "refused")


MAX_COMMENT = 500


class AlreadyDecidedError(Exception):
    pass


@dataclass
class ApprovalRequest:
    id: int
    reservation_id: int
    message: str
    created_at: datetime
    details: dict[str, str] = field(default_factory=dict)
    status: RequestStatus = "pending"
    admin_reply: str | None = None
    agent_note: str | None = None
    comment: str | None = None
    decided_by: DecidedBy | None = None
    decided_at: datetime | None = None

    @property
    def final(self) -> bool:
        return self.status in FINAL_STATUSES

    def _ensure_open(self) -> None:
        if self.final:
            raise AlreadyDecidedError(f"Request {self.id} is already {self.status}")

    def reply(self, message: str) -> None:
        """Free-text answer, the agent classifies it later."""
        self._ensure_open()
        text = message.strip()
        if not text:
            raise ValueError("The reply is empty")
        self.status = "replied"
        self.admin_reply = text
        # old clarification no longer applies
        self.agent_note = None

    def ask_clarification(self, note: str, about: str | None = None) -> None:
        """Back to pending with a note for the administrator."""
        self._ensure_open()
        if about is not None and about != self.admin_reply:
            # the admin wrote again in the meantime, that reply is read first
            return
        self.status = "pending"
        self.agent_note = note.strip()

    def decide(self, decision: Decision, comment: str, decided_by: DecidedBy, at: datetime) -> None:
        self._ensure_open()
        self.status = decision
        self.comment = comment.strip() or None
        self.decided_by = decided_by
        self.decided_at = at
