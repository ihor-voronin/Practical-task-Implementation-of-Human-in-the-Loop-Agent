"""RAG part: ingestion, embeddings, vector store."""

from parking_bot.config import Settings
from parking_bot.rag.embeddings import build_embeddings
from parking_bot.rag.ingest import load_knowledge_base, split_documents
from parking_bot.rag.vector_store import KnowledgeBase, RetrievedChunk, build_knowledge_base

__all__ = [
    "KnowledgeBase",
    "RetrievedChunk",
    "build_embeddings",
    "build_knowledge_base",
    "ingest",
    "load_knowledge_base",
    "split_documents",
]


def ingest(settings: Settings, knowledge_base: KnowledgeBase) -> int:
    """Load, split and index all docs. Returns the number of chunks."""
    documents = load_knowledge_base(settings.public_docs_dir, settings.private_docs_dir)
    chunks = split_documents(
        documents, chunk_size=settings.chunk_size, chunk_overlap=settings.chunk_overlap
    )
    return knowledge_base.add(chunks)
