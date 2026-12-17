"""Chatbot graph."""

from __future__ import annotations

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph

from parking_bot.graph.nodes import Dependencies, make_nodes
from parking_bot.graph.state import ChatState

BRANCHES = ("info", "reservation", "status", "smalltalk", "off_topic")


def _after_guard(state: ChatState) -> str:
    return "output_guard" if state.get("blocked") else "router"


def _after_router(state: ChatState) -> str:
    intent = state.get("intent")
    return intent if intent in BRANCHES else "info"


def build_graph(
    deps: Dependencies, checkpointer: BaseCheckpointSaver | None = None
) -> CompiledStateGraph:
    graph = StateGraph(ChatState)
    for name, node in make_nodes(deps).items():
        graph.add_node(name, node)

    graph.add_edge(START, "input_guard")
    graph.add_conditional_edges("input_guard", _after_guard, ["router", "output_guard"])
    graph.add_conditional_edges("router", _after_router, list(BRANCHES))

    def after_reservation(state: ChatState) -> str:
        # a reservation was stored in this turn and there is an administrator to ask
        if state.get("reservation_id") and deps.admin_agent is not None:
            return "escalate"
        return "approval_updates"

    graph.add_conditional_edges("reservation", after_reservation, ["escalate", "approval_updates"])
    graph.add_edge("escalate", "output_guard")
    # the status branch reports the news itself
    graph.add_edge("status", "output_guard")
    for branch in ("info", "smalltalk", "off_topic"):
        graph.add_edge(branch, "approval_updates")
    graph.add_edge("approval_updates", "output_guard")
    graph.add_edge("output_guard", END)

    return graph.compile(checkpointer=checkpointer or InMemorySaver())
