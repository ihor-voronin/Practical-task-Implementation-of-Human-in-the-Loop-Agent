"""Graph state."""

from __future__ import annotations

from typing import Annotated, Any, Literal, TypedDict

from langchain_core.messages import AnyMessage
from langgraph.graph.message import add_messages

Stage = Literal["idle", "collecting", "confirming"]


class ChatState(TypedDict, total=False):
    # chat history, the checkpointer keeps it per thread
    messages: Annotated[list[AnyMessage], add_messages]

    # reservation in progress
    stage: Stage
    draft: dict[str, Any]

    # details of reservations submitted in this chat, never masked for this user
    own_values: list[str]

    # reservations submitted in this chat, and those still waiting for the administrator
    submitted: list[int]
    awaiting: list[int]

    # per-turn fields, input_guard resets them
    intent: str
    blocked: bool
    guard_category: str | None
    answer: str
    allow: list[str]
    retrieved: list[str]
    redactions: list[str]
    reservation_id: int | None
