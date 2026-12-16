"""Knowledge base: vector store + sensitivity filter."""

from __future__ import annotations

import re
from dataclasses import dataclass

from langchain_core.documents import Document
from langchain_core.embeddings import Embeddings
from langchain_core.vectorstores import InMemoryVectorStore, VectorStore

from parking_bot.config import Settings
from parking_bot.rag.ingest import PUBLIC

# all docs are about the car park, so these words only add noise to the query
_DOMAIN_PHRASES = re.compile(
    r"\b(?:(?:of|at|in|to|near|inside|for)\s+)?(?:the\s+|your\s+)?"
    r"(?:citypark(?:\s+central)?|car\s?park|parking(?:\s+(?:lot|garage))?(?!\s+(?:space|ticket)))\b",
    re.IGNORECASE,
)
_MIN_FOCUSED_WORDS = 2


def focus_query(query: str) -> str:
    """Strip "the car park" and similar from the query before embedding."""
    focused = " ".join(_DOMAIN_PHRASES.sub(" ", query).split())
    return focused if len(re.findall(r"\w+", focused)) >= _MIN_FOCUSED_WORDS else query


@dataclass(frozen=True)
class RetrievedChunk:
    chunk_id: str
    source: str
    sensitivity: str
    text: str


def _to_chunk(document: Document) -> RetrievedChunk:
    return RetrievedChunk(
        chunk_id=document.metadata["chunk_id"],
        source=document.metadata["source"],
        # no label -> private
        sensitivity=document.metadata.get("sensitivity", "private"),
        text=document.page_content,
    )


class KnowledgeBase:
    """Vector store wrapper that returns public chunks only.

    include_private=True is for evaluation, to count what would leak without the filter.
    """

    def __init__(self, store: VectorStore, backend: str) -> None:
        self._store = store
        self.backend = backend

    def add(self, chunks: list[Document]) -> int:
        self._store.add_documents(chunks, ids=[chunk.metadata["chunk_id"] for chunk in chunks])
        return len(chunks)

    def search(
        self, query: str, k: int = 4, *, include_private: bool = False
    ) -> list[RetrievedChunk]:
        query = focus_query(query)
        if self.backend == "milvus":
            expr = None if include_private else f'sensitivity == "{PUBLIC}"'
            documents = self._store.similarity_search(query, k=k, expr=expr)
        else:
            predicate = None
            if not include_private:

                def predicate(document: Document) -> bool:
                    return document.metadata.get("sensitivity") == PUBLIC

            documents = self._store.similarity_search(query, k=k, filter=predicate)

        chunks = [_to_chunk(document) for document in documents]
        if not include_private:
            # the backend filter should be enough, but check again
            chunks = [chunk for chunk in chunks if chunk.sensitivity == PUBLIC]
        return chunks


def build_knowledge_base(
    settings: Settings, embeddings: Embeddings, *, drop_old: bool = False
) -> KnowledgeBase:
    """Build the knowledge base for the configured backend.

    drop_old=True recreates the Milvus collection (used by ingest).
    """
    if settings.vector_backend == "memory":
        return KnowledgeBase(InMemoryVectorStore(embeddings), backend="memory")

    from langchain_milvus import Milvus

    store = Milvus(
        embedding_function=embeddings,
        collection_name=settings.milvus_collection,
        connection_args={"uri": settings.milvus_uri},
        index_params={"index_type": "AUTOINDEX", "metric_type": "COSINE"},
        auto_id=False,
        drop_old=drop_old,
    )
    return KnowledgeBase(store, backend="milvus")
