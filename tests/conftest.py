from __future__ import annotations

import os
from datetime import datetime
from typing import Any

import pytest
from langchain_core.embeddings import Embeddings
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage
from langchain_core.outputs import ChatGeneration, ChatResult

from parking_bot.config import Settings
from parking_bot.db import ParkingRepository, connect, init_db
from parking_bot.graph import Dependencies
from parking_bot.guardrails import PiiRedactor
from parking_bot.rag import build_knowledge_base, ingest
from parking_bot.reservation import ReservationExtraction

NOW = datetime(2030, 5, 1, 12, 0)  # a Wednesday


class KeywordEmbeddings(Embeddings):
    """Bag-of-words embeddings over a small vocabulary."""

    VOCAB = [
        "address", "street", "located", "metro", "pay", "card", "cash", "cancel", "refund",
        "height", "charging", "electric", "pets", "smoking", "speed", "reserve", "reservation",
        "code", "barrier", "phone", "subscriber", "salary", "manager", "accessible", "level",
    ]  # fmt: skip

    def _embed(self, text: str) -> list[float]:
        lowered = text.lower()
        return [float(lowered.count(word)) + 0.01 for word in self.VOCAB]

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [self._embed(text) for text in texts]

    def embed_query(self, text: str) -> list[float]:
        return self._embed(text)


class ScriptedChatModel(BaseChatModel):
    """Replays prepared responses and records the calls."""

    responses: list[AIMessage]
    calls: list[list[Any]] = []

    @property
    def _llm_type(self) -> str:
        return "scripted"

    def bind_tools(self, tools, *, tool_choice=None, **kwargs):
        return self

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        self.calls.append(list(messages))
        if not self.responses:
            raise AssertionError("ScriptedChatModel ran out of responses")
        return ChatResult(generations=[ChatGeneration(message=self.responses.pop(0))])


class FakeAssistant:
    """Fake LLM for graph tests."""

    def __init__(self) -> None:
        self.extractions: list[ReservationExtraction] = []
        self.answer_text: str | None = None
        self.seen_chunks: list[str] = []
        self.pending_seen: list[str | None] = []

    def classify(self, message, history, *, reservation_active):
        lowered = message.lower()
        if any(word in lowered for word in ("reserve", "book a", "reservation for")):
            return "reservation"
        if any(word in lowered for word in ("hello", "thanks", "hi ")):
            return "smalltalk"
        if "weather" in lowered:
            return "off_topic"
        if "?" in lowered:
            return "info"
        return "reservation" if reservation_active else "info"

    def extract_reservation(self, message, draft, *, now, pending):
        self.pending_seen.append(pending)
        return self.extractions.pop(0) if self.extractions else ReservationExtraction()

    def answer(self, question, chunks, history, *, now):
        self.seen_chunks = [chunk.chunk_id for chunk in chunks]
        if self.answer_text is not None:
            return self.answer_text
        return f"Answer based on {', '.join(sorted({chunk.source for chunk in chunks}))}."


@pytest.fixture(scope="session", autouse=True)
def _clean_environment():
    # a real key or PARKING_* overrides from the developer's shell must not change the results
    with pytest.MonkeyPatch.context() as patch:
        for name in list(os.environ):
            if name == "OPENAI_API_KEY" or name.startswith("PARKING_"):
                patch.delenv(name)
        yield


@pytest.fixture
def conn():
    connection = connect(":memory:")
    init_db(connection)
    yield connection
    connection.close()


@pytest.fixture
def repo(conn) -> ParkingRepository:
    return ParkingRepository(conn)


@pytest.fixture(scope="session")
def settings() -> Settings:
    return Settings(_env_file=None, vector_backend="memory", embedding_provider="fake")


@pytest.fixture(scope="session")
def redactor(settings) -> PiiRedactor:
    return PiiRedactor.from_public_docs(settings.public_docs_dir)


@pytest.fixture(scope="session")
def knowledge_base(settings):
    kb = build_knowledge_base(settings, KeywordEmbeddings())
    ingest(settings, kb)
    return kb


@pytest.fixture
def assistant() -> FakeAssistant:
    return FakeAssistant()


@pytest.fixture
def deps(assistant, knowledge_base, repo, redactor) -> Dependencies:
    return Dependencies(
        assistant=assistant,
        knowledge_base=knowledge_base,
        repository=repo,
        redactor=redactor,
        clock=lambda: NOW,
    )
