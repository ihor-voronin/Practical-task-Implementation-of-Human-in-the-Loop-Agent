"""Load the markdown docs and split them into chunks."""

from __future__ import annotations

from pathlib import Path

from langchain_core.documents import Document
from langchain_text_splitters import MarkdownHeaderTextSplitter, RecursiveCharacterTextSplitter

PUBLIC = "public"
PRIVATE = "private"


def _title_of(text: str, fallback: str) -> str:
    for line in text.splitlines():
        if line.startswith("# "):
            return line[2:].strip()
    return fallback


def load_markdown_dir(directory: Path, sensitivity: str) -> list[Document]:
    """Read *.md files from a directory, one Document per file."""
    if sensitivity not in (PUBLIC, PRIVATE):
        raise ValueError(f"Unknown sensitivity: {sensitivity!r}")
    documents = []
    for path in sorted(directory.glob("*.md")):
        text = path.read_text(encoding="utf-8")
        documents.append(
            Document(
                page_content=text,
                metadata={
                    "source": path.stem,
                    "title": _title_of(text, path.stem),
                    "sensitivity": sensitivity,
                },
            )
        )
    return documents


def load_knowledge_base(public_dir: Path, private_dir: Path | None = None) -> list[Document]:
    """Public docs plus internal ones (if the directory exists).

    Internal docs are indexed on purpose: the guardrails have to keep them out.
    """
    documents = load_markdown_dir(public_dir, PUBLIC)
    if private_dir is not None and private_dir.exists():
        documents += load_markdown_dir(private_dir, PRIVATE)
    return documents


def split_documents(
    documents: list[Document], *, chunk_size: int = 600, chunk_overlap: int = 80
) -> list[Document]:
    """Split by markdown section, then by size.

    Chunks get a "<title> - <section>" prefix and a stable chunk_id (<source>#<n>).
    """
    header_splitter = MarkdownHeaderTextSplitter(
        headers_to_split_on=[("#", "h1"), ("##", "section")], strip_headers=True
    )
    size_splitter = RecursiveCharacterTextSplitter(
        chunk_size=chunk_size, chunk_overlap=chunk_overlap
    )

    chunks: list[Document] = []
    for document in documents:
        index = 0
        for section in header_splitter.split_text(document.page_content):
            heading = section.metadata.get("section", "")
            prefix = document.metadata["title"] + (f" - {heading}" if heading else "")
            for piece in size_splitter.split_text(section.page_content):
                chunks.append(
                    Document(
                        page_content=f"{prefix}\n{piece}",
                        metadata={
                            **document.metadata,
                            "section": heading,
                            "chunk_id": f"{document.metadata['source']}#{index}",
                        },
                    )
                )
                index += 1
    return chunks
