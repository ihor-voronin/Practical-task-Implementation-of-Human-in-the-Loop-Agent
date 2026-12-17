import pytest
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

from conftest import NOW, ScriptedChatModel
from parking_bot.assistant import LLMAssistant, build_chat_model, format_context
from parking_bot.config import Settings
from parking_bot.rag import RetrievedChunk
from parking_bot.reservation import ReservationDraft
from parking_bot.tools import build_sql_tools

CHUNK = RetrievedChunk(
    "location#0", "location", "Address", "public", "Address: 14 Riverside Street."
)


def _call(name, args, call_id="call-1"):
    return AIMessage(content="", tool_calls=[{"name": name, "args": args, "id": call_id}])


def _assistant(repo, *responses):
    model = ScriptedChatModel(responses=list(responses), calls=[])
    return LLMAssistant(model, build_sql_tools(repo, lambda: NOW)), model


def test_classify_returns_model_decision(repo):
    assistant, model = _assistant(repo, _call("RouteDecision", {"intent": "reservation"}))

    assert assistant.classify("book a space", [], reservation_active=False) == "reservation"
    assert "exactly one intent" in model.calls[0][0].content


def test_classify_knows_the_status_intent(repo):
    assistant, _ = _assistant(repo, _call("RouteDecision", {"intent": "status"}))

    assert assistant.classify("is it confirmed?", [], reservation_active=False) == "status"


def test_classify_falls_back_to_info_on_garbage(repo):
    assistant, _ = _assistant(repo, _call("RouteDecision", {"intent": "nonsense"}))

    assert assistant.classify("???", [], reservation_active=False) == "info"


def test_extract_reservation_parses_tool_call(repo):
    assistant, model = _assistant(
        repo,
        _call("ReservationExtraction", {"first_name": "Olena", "start_at": "2030-05-06T10:00"}),
    )

    extraction = assistant.extract_reservation(
        "I'm Olena, from Monday 10am", ReservationDraft(), now=NOW, pending="first name"
    )

    assert extraction.first_name == "Olena"
    assert extraction.start_at == "2030-05-06T10:00"
    assert extraction.car_number is None
    prompt = model.calls[0][0].content
    assert "2030-05-01T12:00 (Wednesday)" in prompt and "first name" in prompt


def test_extract_reservation_returns_empty_when_model_does_not_call_tool(repo):
    assistant, _ = _assistant(repo, AIMessage(content="I cannot do that"))

    extraction = assistant.extract_reservation("hm", ReservationDraft(), now=NOW, pending=None)

    assert extraction.model_dump(exclude_none=True) == {}


def test_answer_uses_context_without_tools(repo):
    assistant, model = _assistant(repo, AIMessage(content="It is at 14 Riverside Street."))

    answer = assistant.answer("Where are you?", [CHUNK], [HumanMessage("hi")], now=NOW)

    assert answer == "It is at 14 Riverside Street."
    assert "[location#0]" in model.calls[0][0].content


def test_answer_runs_sql_tool_and_feeds_result_back(repo):
    assistant, model = _assistant(
        repo, _call("get_prices", {}), AIMessage(content="Parking costs 40 UAH per hour.")
    )

    answer = assistant.answer("How much per hour?", [], [], now=NOW)

    assert answer == "Parking costs 40 UAH per hour."
    tool_message = model.calls[1][-1]
    assert isinstance(tool_message, ToolMessage)
    assert "hourly: 40 UAH per hour" in tool_message.content


def test_answer_survives_unknown_tool_and_stops_after_limit(repo):
    looping = [_call("drop_database", {}, f"call-{n}") for n in range(10)]
    assistant, model = _assistant(repo, *looping)

    answer = assistant.answer("hack", [], [], now=NOW)

    assert "could not find" in answer
    assert len(model.calls) == 4
    assert "Unknown tool" in model.calls[1][-1].content


def test_format_context_handles_no_chunks():
    assert "no relevant documents" in format_context([])
    assert format_context([CHUNK]).startswith("[location#0]")


def test_build_chat_model_requires_api_key(monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)

    with pytest.raises(RuntimeError, match="OPENAI_API_KEY"):
        build_chat_model(Settings(_env_file=None))
