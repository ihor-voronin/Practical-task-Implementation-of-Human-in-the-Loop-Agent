import sys
import types
from array import array

import pytest

from parking_bot.config import Settings
from parking_bot.rag.embeddings import (
    FASTEMBED_DEFAULT_MODEL,
    FastEmbedEmbeddings,
    build_embeddings,
)


def test_fake_provider_is_deterministic():
    embeddings = build_embeddings(Settings(_env_file=None, embedding_provider="fake"))

    assert embeddings.embed_query("parking") == embeddings.embed_query("parking")
    assert len(embeddings.embed_query("parking")) == 64


def test_openai_provider_needs_a_key():
    with pytest.raises(RuntimeError, match="OPENAI_API_KEY"):
        build_embeddings(Settings(_env_file=None, embedding_provider="openai"))


def test_openai_provider_uses_the_configured_model():
    settings = Settings(
        _env_file=None, openai_api_key="test-key", embedding_model="text-embedding-3-large"
    )

    assert build_embeddings(settings).model == "text-embedding-3-large"


@pytest.fixture
def fake_fastembed(monkeypatch):
    class TextEmbedding:
        def __init__(self, model_name):
            self.model_name = model_name

        def embed(self, texts):
            return (array("d", [len(text), 1.0]) for text in texts)

        def query_embed(self, text):
            return iter([array("d", [len(text), 2.0])])

    monkeypatch.setitem(
        sys.modules, "fastembed", types.SimpleNamespace(TextEmbedding=TextEmbedding)
    )


def test_fastembed_provider_falls_back_from_the_openai_model_name(fake_fastembed):
    embeddings = build_embeddings(Settings(_env_file=None, embedding_provider="fastembed"))

    assert isinstance(embeddings, FastEmbedEmbeddings)
    assert embeddings.model_name == FASTEMBED_DEFAULT_MODEL


def test_fastembed_wrapper_returns_plain_lists(fake_fastembed):
    embeddings = FastEmbedEmbeddings("some-model")

    assert embeddings.embed_documents(["ab", "abcd"]) == [[2.0, 1.0], [4.0, 1.0]]
    assert embeddings.embed_query("abc") == [3.0, 2.0]
