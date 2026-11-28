"""Ingested documents and their retrievable chunks (with embeddings).

    candidates ──1:N──► documents ──1:N──► document_chunks (text + vector)

The original text and its location (page / heading) are stored with every
vector: retrieval finds a chunk by its vector, and the text and location are
the evidence shown to users. A vector alone could not be cited.
"""

import uuid
from typing import TYPE_CHECKING

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    CheckConstraint,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
    select,
)
from sqlalchemy.orm import Mapped, column_property, mapped_column, relationship

from portfolio_ai.db.base import Base
from portfolio_ai.ingestion.types import FileType
from portfolio_ai.models.enums import DocumentType, text_enum
from portfolio_ai.models.mixins import TimestampMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from portfolio_ai.models.candidate import Candidate

# Size of the embedding column, fixed by migration 0003 and ADR-0006 (voyage-4).
# The EMBEDDING_DIMENSIONS setting must match it; ingestion refuses to run if
# it doesn't. Changing it needs a new migration and re-embedding all chunks.
EMBEDDING_COLUMN_DIMENSIONS = 1024


class Document(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """One ingested file. Re-uploading replaces its chunks in place (ADR-0007)."""

    __tablename__ = "documents"
    __table_args__ = (
        # The same file (same bytes) can only be ingested once per candidate.
        UniqueConstraint(
            "candidate_id", "sha256", name="uq_documents_candidate_sha256"
        ),
        CheckConstraint("sha256 ~ '^[0-9a-f]{64}$'", name="sha256_format"),
        CheckConstraint("size_bytes > 0", name="size_positive"),
        CheckConstraint("character_count >= 0", name="character_count_non_negative"),
        CheckConstraint(
            "embedding_dimensions > 0", name="embedding_dimensions_positive"
        ),
    )

    candidate_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("candidates.id", ondelete="CASCADE"), index=True
    )
    title: Mapped[str] = mapped_column(String(300))
    file_name: Mapped[str] = mapped_column(String(255))
    file_type: Mapped[FileType] = mapped_column(text_enum(FileType, "file_type"))
    document_type: Mapped[DocumentType] = mapped_column(
        text_enum(DocumentType, "document_type")
    )
    size_bytes: Mapped[int] = mapped_column(Integer)
    page_count: Mapped[int | None] = mapped_column(Integer)
    character_count: Mapped[int] = mapped_column(Integer)
    # Fingerprint of the file's bytes: detects duplicate uploads.
    sha256: Mapped[str] = mapped_column(String(64))
    # Which model produced this document's vectors (ADR-0006), so vectors from
    # different models are never compared unnoticed.
    embedding_model: Mapped[str] = mapped_column(String(100))
    embedding_dimensions: Mapped[int] = mapped_column(Integer)

    candidate: Mapped["Candidate"] = relationship(back_populates="documents")
    chunks: Mapped[list["DocumentChunk"]] = relationship(
        back_populates="document",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="DocumentChunk.chunk_index",
    )

    def __repr__(self) -> str:
        return f"Document(id={self.id!r}, file_name={self.file_name!r})"


class DocumentChunk(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """One retrievable passage of a document, with its embedding."""

    __tablename__ = "document_chunks"
    __table_args__ = (
        UniqueConstraint(
            "document_id", "chunk_index", name="uq_document_chunks_document_index"
        ),
        CheckConstraint("chunk_index >= 0", name="chunk_index_non_negative"),
        CheckConstraint("token_count > 0", name="token_count_positive"),
    )

    document_id: Mapped[uuid.UUID] = mapped_column(
        # No separate index: the unique (document_id, chunk_index) index
        # starts with document_id, so it already serves lookups by document.
        ForeignKey("documents.id", ondelete="CASCADE")
    )
    chunk_index: Mapped[int] = mapped_column(Integer)
    text: Mapped[str] = mapped_column(Text)
    token_count: Mapped[int] = mapped_column(Integer)
    page_number: Mapped[int | None] = mapped_column(Integer)
    heading: Mapped[str | None] = mapped_column(String(300))
    embedding: Mapped[list[float]] = mapped_column(Vector(EMBEDDING_COLUMN_DIMENSIONS))

    document: Mapped["Document"] = relationship(back_populates="chunks")


# HNSW: an approximate nearest-neighbour index. It links each vector to its
# close neighbours in a layered graph, so a search hops towards the query
# instead of comparing against every row. vector_cosine_ops makes it serve the
# cosine-distance operator (<=>) used for retrieval. m / ef_construction are
# pgvector's defaults (graph connectivity / build-time search breadth).
Index(
    "ix_document_chunks_embedding_hnsw",
    DocumentChunk.embedding,
    postgresql_using="hnsw",
    postgresql_with={"m": 16, "ef_construction": 64},
    postgresql_ops={"embedding": "vector_cosine_ops"},
)

# Number of chunks, loaded together with each Document (a correlated subquery),
# so listing documents doesn't need to load every chunk.
Document.chunk_count = column_property(
    select(func.count(DocumentChunk.id))
    .where(DocumentChunk.document_id == Document.id)
    .correlate_except(DocumentChunk)
    .scalar_subquery()
)
