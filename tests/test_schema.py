import pytest

from bi_chatbot.config import DATASETS
from bi_chatbot.schema import (
    SchemaChunk,
    SchemaError,
    SchemaIndex,
    load_schema,
    select_schema_context,
    split_schema,
)
from tests.conftest import FakeEmbeddings


def test_split_schema_keeps_small_table_intact():
    content = (
        "# Database\n\n## Table A\n\n| col | type |\n|---|---|\n| id | int |\n"
        "\n## Table B\n\n| col | type |\n|---|---|\n| id | int |\n"
    )
    chunks = split_schema(content)
    assert len(chunks) >= 2
    assert any(chunk.title == "Table A" for chunk in chunks)
    assert any("| id | int |" in chunk.content for chunk in chunks)


def test_split_schema_splits_long_sections():
    content = "# DB\n\n## Long\n\n" + ("word " * 1200)
    chunks = split_schema(content)
    assert len(chunks) > 1
    assert all(chunk.title.startswith("Long") for chunk in chunks)


def test_load_schema_missing_file_raises(tmp_path):
    spec = DATASETS["sales"]
    broken = type(spec)(
        key="broken",
        label="Broken",
        schema_prefix="broken",
        schema_path=tmp_path / "missing.md",
        index_dir=tmp_path / "index",
        table_count=1,
        description="",
        default_schema_mode="Full schema",
        example_questions=(),
        follow_up_questions=(),
    )
    with pytest.raises(SchemaError):
        load_schema(broken)


def test_select_full_schema():
    dataset = DATASETS["sales"]
    context = select_schema_context(dataset, "Full schema", "question", None)
    assert context.mode == "Full schema"
    assert context.chunks[0].title == "Full schema"
    assert dataset.schema_path.read_text(encoding="utf-8")[:20] in context.text


def test_select_rag_requires_index():
    with pytest.raises(SchemaError):
        select_schema_context(DATASETS["olist"], "RAG", "question", None)


class FakeIndex:
    def retrieve(self, query, k=4):
        return [SchemaChunk("A", "alpha"), SchemaChunk("B", "beta")]


def test_select_rag_joins_chunks():
    context = select_schema_context(DATASETS["olist"], "RAG", "question", FakeIndex())
    assert context.mode == "RAG"
    assert "alpha" in context.text and "beta" in context.text
    assert len(context.chunks) == 2


def test_schema_index_builds_and_reloads(tmp_path):
    spec = DATASETS["sales"]
    dataset = type(spec)(
        key="tiny",
        label="Tiny",
        schema_prefix="tiny",
        schema_path=tmp_path / "schema.md",
        index_dir=tmp_path / "index",
        table_count=1,
        description="",
        default_schema_mode="RAG",
        example_questions=(),
        follow_up_questions=(),
    )
    dataset.schema_path.write_text("# Tiny\n\n## Table\n\n| id | int |", encoding="utf-8")
    embeddings = FakeEmbeddings()

    index = SchemaIndex(dataset, embeddings)
    assert index.is_cached is False
    chunks = index.retrieve("id", k=1)
    assert chunks
    assert index.is_cached is True

    calls = embeddings.calls
    reopened = SchemaIndex(dataset, embeddings)
    assert embeddings.calls == calls
    assert reopened.retrieve("id", k=1)
