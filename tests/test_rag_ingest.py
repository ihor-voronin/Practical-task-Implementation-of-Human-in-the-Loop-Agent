import pytest

from parking_bot.config import Settings
from parking_bot.rag.ingest import (
    PRIVATE,
    PUBLIC,
    load_knowledge_base,
    load_markdown_dir,
    split_documents,
)

SETTINGS = Settings(_env_file=None)


def _write(directory, name, text):
    directory.mkdir(parents=True, exist_ok=True)
    (directory / name).write_text(text, encoding="utf-8")


def test_load_markdown_dir_tags_documents(tmp_path):
    _write(tmp_path, "location.md", "# Location\n\n## Address\n\n14 Riverside Street.")

    (document,) = load_markdown_dir(tmp_path, PUBLIC)

    assert document.metadata == {"source": "location", "title": "Location", "sensitivity": PUBLIC}


def test_load_markdown_dir_rejects_unknown_sensitivity(tmp_path):
    with pytest.raises(ValueError):
        load_markdown_dir(tmp_path, "secret")


def test_load_knowledge_base_marks_private_documents(tmp_path):
    _write(tmp_path / "static", "faq.md", "# FAQ\n\n## Q\n\nA.")
    _write(tmp_path / "private", "staff.md", "# Staff\n\n## People\n\nInternal.")

    documents = load_knowledge_base(tmp_path / "static", tmp_path / "private")

    assert {d.metadata["source"]: d.metadata["sensitivity"] for d in documents} == {
        "faq": PUBLIC,
        "staff": PRIVATE,
    }


def test_split_documents_assigns_stable_unique_ids(tmp_path):
    _write(tmp_path, "rules.md", "# Rules\n\n## Speed\n\n" + "Drive slowly. " * 120)

    chunks = split_documents(load_markdown_dir(tmp_path, PUBLIC), chunk_size=200, chunk_overlap=20)
    ids = [chunk.metadata["chunk_id"] for chunk in chunks]

    assert len(chunks) > 1
    assert ids == [f"rules#{n}" for n in range(len(chunks))]
    assert all(chunk.page_content.startswith("Rules - Speed\n") for chunk in chunks)
    assert all(chunk.metadata["section"] == "Speed" for chunk in chunks)


def test_repository_documents_are_split_and_labelled():
    documents = load_knowledge_base(SETTINGS.public_docs_dir, SETTINGS.private_docs_dir)
    chunks = split_documents(documents)
    ids = [chunk.metadata["chunk_id"] for chunk in chunks]

    assert len(ids) == len(set(ids))
    assert {c.metadata["sensitivity"] for c in chunks} == {PUBLIC, PRIVATE}
    assert all(len(chunk.page_content) < 900 for chunk in chunks)
