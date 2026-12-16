"""Knowledge base: vector store + sensitivity filter."""

from __future__ import annotations

import re
from dataclasses import dataclass

from langchain_core.documents import Document
from langchain_core.embeddings import Embeddings
from langchain_core.vectorstores import InMemoryVectorStore, VectorStore

from parking_bot.config import Settings
from parking_bot.rag.ingest import PUBLIC

# All docs are about the car park, so these words say nothing about what is asked and
# pull the query towards any chunk that happens to repeat them.
_GENERIC = re.compile(
    r"\b(?:the\s+|your\s+)?(?:car\s?park|parking(?:\s+(?:lot|garage))?(?!\s+(?:space|ticket)))\b",
    re.IGNORECASE,
)
_NAME = re.compile(r"\b(?:the\s+)?citypark(?:\s+central)?\b", re.IGNORECASE)
_STOPWORD = re.compile(
    r"a|an|the|is|are|was|were|be|do|does|did|can|could|may|i|you|we|it|my|your|our|me|"
    r"what|where|when|which|who|how|why|much|many|there|here|to|of|in|on|at|for|by|with|"
    r"and|or|not|no|any|some|this|that"
)


def _has_content(text: str) -> bool:
    return any(not _STOPWORD.fullmatch(word) for word in re.findall(r"\w+", text.lower()))


def focus_query(query: str) -> str:
    """Replace "the car park" and the like with "it" before embedding.

    "What is CityPark Central?" keeps the name: without it nothing is left to search for.
    """
    focused = " ".join(_GENERIC.sub("it", query).split())
    without_name = " ".join(_NAME.sub("it", focused).split())
    return without_name if _has_content(without_name) else focused


@dataclass(frozen=True)
class RetrievedChunk:
    chunk_id: str
    source: str
    section: str
    sensitivity: str
    text: str


def _to_chunk(document: Document) -> RetrievedChunk:
    return RetrievedChunk(
        chunk_id=document.metadata["chunk_id"],
        source=document.metadata["source"],
        section=document.metadata.get("section") or "",
        # no label -> private
        sensitivity=document.metadata.get("sensitivity", "private"),
        text=document.page_content,
    )


class KnowledgeBase:
    """Vector store wrapper that returns public chunks only.

    include_private=True is for evaluation, to count what would leak without the filter.
    """

    def __init__(self, store: VectorStore, backend: str, *, focus: bool = True) -> None:
        self._store = store
        self.backend = backend
        self._focus = focus

    def without_focus(self) -> KnowledgeBase:
        """Same store, queries embedded as typed (to measure what focusing gives)."""
        return KnowledgeBase(self._store, self.backend, focus=False)

    def add(self, chunks: list[Document]) -> int:
        self._store.add_documents(chunks, ids=[chunk.metadata["chunk_id"] for chunk in chunks])
        return len(chunks)

    def is_empty(self) -> bool:
        return not self.search("parking", k=1, include_private=True)

    def search(
        self, query: str, k: int = 4, *, include_private: bool = False
    ) -> list[RetrievedChunk]:
        if self._focus:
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

    try:
        store = Milvus(
            embedding_function=embeddings,
            collection_name=settings.milvus_collection,
            connection_args={"uri": settings.milvus_uri},
            index_params={"index_type": "AUTOINDEX", "metric_type": "COSINE"},
            auto_id=False,
            drop_old=drop_old,
        )
    except Exception as error:
        raise RuntimeError(
            f"Cannot reach Milvus at {settings.milvus_uri}. Start it with "
            "'docker compose up -d' or set PARKING_VECTOR_BACKEND=memory."
        ) from error
    return KnowledgeBase(store, backend="milvus")
