"""Schema loading, markdown-aware chunking, and FAISS retrieval."""

from __future__ import annotations

import shutil
from dataclasses import dataclass
from typing import Protocol

from langchain_community.vectorstores import FAISS
from langchain_core.documents import Document
from langchain_core.embeddings import Embeddings
from langchain_text_splitters import (
    MarkdownHeaderTextSplitter,
    RecursiveCharacterTextSplitter,
)

from .config import (
    DEFAULT_RETRIEVAL_K,
    SCHEMA_CHUNK_OVERLAP,
    SCHEMA_CHUNK_SIZE,
    DatasetSpec,
)
from .logging_config import get_logger

logger = get_logger("schema")


class SchemaError(Exception):
    """Raised when schema documentation cannot be loaded or chunked."""


@dataclass(frozen=True)
class SchemaChunk:
    title: str
    content: str


@dataclass(frozen=True)
class SchemaContext:
    text: str
    chunks: tuple[SchemaChunk, ...]
    mode: str


class SchemaRetriever(Protocol):
    def retrieve(self, query: str, k: int = DEFAULT_RETRIEVAL_K) -> list[SchemaChunk]: ...


_MARKDOWN_SPLITTER = MarkdownHeaderTextSplitter(
    headers_to_split_on=[("#", "h1"), ("##", "h2"), ("###", "h3")]
)
_SECTION_SPLITTER = RecursiveCharacterTextSplitter(
    chunk_size=SCHEMA_CHUNK_SIZE,
    chunk_overlap=SCHEMA_CHUNK_OVERLAP,
    separators=["\n\n", "\n", ". ", " "],
)


def load_schema(dataset: DatasetSpec) -> str:
    """Read a dataset's schema markdown."""
    try:
        content = dataset.schema_path.read_text(encoding="utf-8")
    except OSError as exc:
        raise SchemaError(
            f"Could not read the schema document at {dataset.schema_path}: {exc}"
        ) from exc

    if not content.strip():
        raise SchemaError(f"The schema document at {dataset.schema_path} is empty.")
    return content


def split_schema(content: str) -> list[SchemaChunk]:
    """Split markdown by headings while keeping table sections intact."""
    sections = _MARKDOWN_SPLITTER.split_text(content)
    chunks: list[SchemaChunk] = []

    for index, section in enumerate(sections):
        title = (
            section.metadata.get("h3")
            or section.metadata.get("h2")
            or section.metadata.get("h1")
            or f"Schema section {index + 1}"
        )
        text = section.page_content.strip()
        if not text:
            continue

        if len(text) <= SCHEMA_CHUNK_SIZE:
            chunks.append(SchemaChunk(title=str(title), content=text))
            continue

        parts = [part.strip() for part in _SECTION_SPLITTER.split_text(text) if part.strip()]
        if len(parts) <= 1:
            chunks.append(SchemaChunk(title=str(title), content=text))
            continue

        for part_index, part in enumerate(parts, start=1):
            chunks.append(
                SchemaChunk(title=f"{title} ({part_index})", content=part)
            )

    if not chunks:
        raise SchemaError("No schema sections could be extracted from the document.")
    return chunks


class SchemaIndex:
    """A lazily loaded FAISS index over one dataset's schema documentation."""

    def __init__(self, dataset: DatasetSpec, embeddings: Embeddings) -> None:
        self.dataset = dataset
        self.embeddings = embeddings
        self._store: FAISS | None = None
        self._chunk_count = 0

    @property
    def is_cached(self) -> bool:
        return (self.dataset.index_dir / "index.faiss").exists()

    def _build(self) -> int:
        chunks = split_schema(load_schema(self.dataset))
        documents = [
            Document(page_content=chunk.content, metadata={"title": chunk.title})
            for chunk in chunks
        ]
        self.dataset.index_dir.mkdir(parents=True, exist_ok=True)
        self._store = FAISS.from_documents(documents, self.embeddings)
        self._store.save_local(str(self.dataset.index_dir))
        self._chunk_count = len(chunks)
        logger.info(
            "Built schema index for %s with %d chunks at %s",
            self.dataset.key,
            self._chunk_count,
            self.dataset.index_dir,
        )
        return self._chunk_count

    def _load(self) -> None:
        if self._store is not None:
            return

        if self.is_cached:
            try:
                self._store = FAISS.load_local(
                    str(self.dataset.index_dir),
                    self.embeddings,
                    allow_dangerous_deserialization=True,
                )
                logger.info("Loaded schema index for %s", self.dataset.key)
                return
            except Exception:  # a corrupt cache should rebuild
                logger.exception("Could not load schema index; rebuilding")

        self._build()

    def retrieve(self, query: str, k: int = DEFAULT_RETRIEVAL_K) -> list[SchemaChunk]:
        """Return the schema sections most relevant to a question."""
        self._load()
        if self._store is None:
            raise SchemaError("The schema index could not be initialized.")

        documents = self._store.similarity_search(query, k=k)
        return [
            SchemaChunk(
                title=str(document.metadata.get("title", "Schema section")),
                content=document.page_content,
            )
            for document in documents
        ]

    def rebuild(self) -> int:
        """Delete the cached index, rebuild it, and return the chunk count."""
        shutil.rmtree(self.dataset.index_dir, ignore_errors=True)
        self._store = None
        self._chunk_count = 0
        return self._build()


def select_schema_context(
    dataset: DatasetSpec,
    mode: str,
    question: str,
    index: SchemaRetriever | None,
) -> SchemaContext:
    """Return the schema text sent to the SQL model for this question."""
    if mode == "Full schema":
        content = load_schema(dataset)
        chunk = SchemaChunk(title="Full schema", content=content)
        return SchemaContext(text=content, chunks=(chunk,), mode=mode)

    if mode != "RAG":
        raise SchemaError(f"Unknown schema mode: {mode}")

    if index is None:
        raise SchemaError(
            "RAG mode needs a schema index. Add OPENAI_API_KEY or switch to "
            "Full schema."
        )

    chunks = tuple(index.retrieve(question, k=DEFAULT_RETRIEVAL_K))
    if not chunks:
        raise SchemaError("No relevant schema sections were retrieved.")

    text = "\n\n---\n\n".join(chunk.content for chunk in chunks)
    return SchemaContext(text=text, chunks=chunks, mode=mode)
