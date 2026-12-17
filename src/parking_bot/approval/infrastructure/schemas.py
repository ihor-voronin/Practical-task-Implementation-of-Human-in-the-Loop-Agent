"""JSON shapes of the admin API."""

from __future__ import annotations

from dataclasses import asdict
from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, Field, StringConstraints

from parking_bot.approval.domain import ApprovalRequest, DecidedBy, Decision, RequestStatus
from parking_bot.approval.domain.request import MAX_COMMENT

MAX_MESSAGE = 2000


class NewRequestIn(BaseModel):
    reservation_id: int = Field(gt=0, lt=2**63)
    message: str = Field(min_length=1, max_length=MAX_MESSAGE)
    details: dict[str, str] = Field(default_factory=dict)


class ReplyIn(BaseModel):
    message: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=MAX_MESSAGE)
    ]


class DecisionIn(BaseModel):
    decision: Decision
    comment: str = Field(default="", max_length=MAX_COMMENT)
    decided_by: DecidedBy = "administrator"


class ClarifyIn(BaseModel):
    message: str = Field(min_length=1, max_length=MAX_COMMENT)
    # the reply the agent could not read
    about: str | None = None


class RequestOut(BaseModel):
    id: int
    reservation_id: int
    message: str
    details: dict[str, str]
    status: RequestStatus
    admin_reply: str | None
    agent_note: str | None
    comment: str | None
    decided_by: str | None
    created_at: datetime
    decided_at: datetime | None

    @classmethod
    def from_domain(cls, request: ApprovalRequest) -> RequestOut:
        return cls(**asdict(request))

    def to_domain(self) -> ApprovalRequest:
        return ApprovalRequest(**self.model_dump())
