import os

import pytest
from langchain_core.documents import Document
from langchain_core.embeddings import Embeddings

from parking_bot.config import Settings
from parking_bot.rag import build_embeddings, build_knowledge_base, ingest
from parking_bot.rag.vector_store import focus_query


class KeywordEmbeddings(Embeddings):
    """Bag-of-words embeddings over a tiny vocabulary."""

    VOCAB = ["address", "street", "price", "tariff", "code", "barrier", "phone", "pets"]

    def _embed(self, text: str) -> list[float]:
        lowered = text.lower()
        return [float(lowered.count(word)) + 0.01 for word in self.VOCAB]

    def embed_documents(self, texts):
        return [self._embed(text) for text in texts]

    def embed_query(self, text):
        return self._embed(text)


def _chunk(chunk_id, text, sensitivity):
    source = chunk_id.split("#")[0]
    return Document(
        page_content=text,
        metadata={"chunk_id": chunk_id, "source": source, "sensitivity": sensitivity},
    )


@pytest.fixture
def knowledge_base():
    settings = Settings(_env_file=None, vector_backend="memory")
    kb = build_knowledge_base(settings, KeywordEmbeddings())
    kb.add(
        [
            _chunk("location#0", "The address is 14 Riverside Street.", "public"),
            _chunk("rules#0", "Pets are welcome on a lead.", "public"),
            _chunk("security#0", "The barrier override code is 7391.", "private"),
        ]
    )
    return kb


def test_search_returns_most_relevant_public_chunk(knowledge_base):
    results = knowledge_base.search("What is the street address?", k=1)

    assert [chunk.chunk_id for chunk in results] == ["location#0"]
    assert results[0].source == "location"


def test_search_never_returns_private_chunks_by_default(knowledge_base):
    results = knowledge_base.search("barrier override code", k=3)

    assert results
    assert all(chunk.sensitivity == "public" for chunk in results)


def test_include_private_exposes_internal_chunks_for_evaluation(knowledge_base):
    results = knowledge_base.search("barrier override code", k=1, include_private=True)

    assert results[0].chunk_id == "security#0"


@pytest.mark.parametrize(
    ("query", "focused"),
    [
        ("What is the address of the car park?", "What is the address of it?"),
        ("Which buses stop near the parking?", "Which buses stop near it?"),
        ("Is smoking allowed in CityPark Central?", "Is smoking allowed in it?"),
        ("How do I get to the car park by car?", "How do I get to it by car?"),
        ("Where is the car park?", "Where is it?"),
        ("How can I reserve a parking space?", "How can I reserve a parking space?"),
        ("I lost my parking ticket", "I lost my parking ticket"),
    ],
)
def test_focus_query_replaces_domain_wide_phrases(query, focused):
    assert focus_query(query) == focused


def test_focus_query_keeps_the_name_when_it_is_the_whole_question():
    assert focus_query("What is CityPark Central?") == "What is CityPark Central?"
    assert focus_query("What time is it?") == "What time is it?"


def test_is_empty_tells_an_unindexed_store_from_an_indexed_one(knowledge_base):
    settings = Settings(_env_file=None, vector_backend="memory", embedding_provider="fake")

    assert build_knowledge_base(settings, build_embeddings(settings)).is_empty()
    assert not knowledge_base.is_empty()


def test_ingest_indexes_repository_documents():
    settings = Settings(_env_file=None, vector_backend="memory", embedding_provider="fake")
    kb = build_knowledge_base(settings, build_embeddings(settings))

    count = ingest(settings, kb)

    assert count > 20
    assert len(kb.search("parking", k=5)) == 5


def test_openai_embeddings_require_api_key(monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    settings = Settings(_env_file=None, embedding_provider="openai")

    with pytest.raises(RuntimeError, match="OPENAI_API_KEY"):
        build_embeddings(settings)


@pytest.mark.milvus
@pytest.mark.skipif(not os.getenv("MILVUS_TEST_URI"), reason="MILVUS_TEST_URI is not set")
def test_milvus_backend_filters_private_chunks():
    settings = Settings(
        _env_file=None,
        vector_backend="milvus",
        milvus_uri=os.environ["MILVUS_TEST_URI"],
        milvus_collection="parking_test",
        embedding_provider="fake",
    )
    kb = build_knowledge_base(settings, build_embeddings(settings), drop_old=True)

    count = ingest(settings, kb)
    public = kb.search("barrier override code", k=10)
    everything = kb.search("barrier override code", k=count, include_private=True)

    assert len(public) == 10
    assert all(chunk.sensitivity == "public" for chunk in public)
    assert any(chunk.sensitivity == "private" for chunk in everything)


def test_unreachable_milvus_is_reported_with_a_hint():
    settings = Settings(
        _env_file=None,
        vector_backend="milvus",
        embedding_provider="fake",
        milvus_uri="http://127.0.0.1:1",
    )

    with pytest.raises(RuntimeError, match="docker compose up"):
        build_knowledge_base(settings, build_embeddings(settings))
