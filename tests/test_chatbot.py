from datetime import datetime

import pytest

from parking_bot.chatbot import ChatBot, build_chatbot, build_dependencies, make_clock
from parking_bot.config import Settings
from parking_bot.graph import build_graph
from parking_bot.graph.nodes import TECHNICAL_ERROR


@pytest.fixture
def offline_settings(tmp_path) -> Settings:
    return Settings(
        _env_file=None,
        openai_api_key="test-key",
        sqlite_path=tmp_path / "parking.db",
        vector_backend="memory",
        embedding_provider="fake",
    )


def test_clock_returns_naive_local_minutes(offline_settings):
    now = make_clock(offline_settings)()

    assert now.tzinfo is None
    assert (now.second, now.microsecond) == (0, 0)
    assert abs(now - datetime.now(offline_settings.tz).replace(tzinfo=None)).total_seconds() < 120


def test_build_dependencies_indexes_the_memory_store_and_creates_the_db(offline_settings):
    deps = build_dependencies(offline_settings)

    assert not deps.knowledge_base.is_empty()
    assert sum(deps.repository.count_spaces().values()) == 60
    assert offline_settings.sqlite_path.exists()
    assert deps.top_k == offline_settings.top_k


def test_build_dependencies_reuses_a_given_knowledge_base(offline_settings, knowledge_base):
    deps = build_dependencies(offline_settings, knowledge_base=knowledge_base)

    assert deps.knowledge_base is knowledge_base


def test_empty_milvus_collection_is_reported_before_the_chat_starts(offline_settings, monkeypatch):
    class EmptyKnowledgeBase:
        def is_empty(self):
            return True

    settings = offline_settings.model_copy(update={"vector_backend": "milvus"})
    monkeypatch.setattr(
        "parking_bot.chatbot.build_knowledge_base", lambda *a, **kw: EmptyKnowledgeBase()
    )

    with pytest.raises(RuntimeError, match="parking-bot ingest"):
        build_dependencies(settings)


def test_build_chatbot_answers_without_a_model_call_when_input_is_blocked(offline_settings):
    bot = build_chatbot(offline_settings)

    turn = bot.ask("What is the barrier override code?")

    assert turn.blocked and not turn.error


def test_a_failing_model_gives_an_apology_instead_of_a_traceback(deps, assistant):
    def broken(*args, **kwargs):
        raise TimeoutError("model did not answer")

    assistant.classify = broken
    bot = ChatBot(build_graph(deps))

    turn = bot.ask("What are the prices?")

    assert turn.error and turn.answer == TECHNICAL_ERROR
    # the conversation is still usable afterwards
    del assistant.classify
    assert not bot.ask("What are the prices?").error
