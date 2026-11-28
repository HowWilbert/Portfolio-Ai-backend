"""Semantic retrieval: find the stored chunks most relevant to a question.

    question ──► embed (input_type="query")
             ──► SQL: nearest chunks by cosine distance, filtered by candidate,
                 embedding model and (optionally) document type
             ──► drop chunks below the similarity threshold
             ──► RetrievedChunk list, best first

This module is deliberately independent of the LLM (handoff Milestone 7): it
returns evidence, and can be tested and evaluated on its own. In Milestone 8
the retrieved chunks become the only document material the LLM may use.

Similarity = 1 - cosine distance, so higher is more relevant. The threshold
lets retrieval answer "nothing relevant found" instead of always returning
top_k chunks, which is what allows the assistant to acknowledge missing
information rather than stretching weak evidence.
"""

import uuid
from collections.abc import Sequence
from dataclasses import dataclass

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from portfolio_ai.ai.embeddings import EmbeddingProvider
from portfolio_ai.models import Document, DocumentChunk
from portfolio_ai.models.enums import DocumentType

MAX_TOP_K = 20


@dataclass(frozen=True, slots=True)
class RetrievedChunk:
    """One piece of evidence: the chunk, how relevant it is, and its source."""

    chunk_id: uuid.UUID
    chunk_index: int
    text: str
    similarity: float  # 1 - cosine distance; higher is more relevant
    page_number: int | None
    heading: str | None
    document_id: uuid.UUID
    document_title: str
    document_type: DocumentType
    file_name: str


@dataclass(frozen=True, slots=True)
class RetrievalResult:
    query: str
    top_k: int
    min_similarity: float
    embedding_model: str
    chunks: list[RetrievedChunk]


def retrieve_chunks(
    session: Session,
    *,
    candidate_id: uuid.UUID,
    query: str,
    provider: EmbeddingProvider,
    top_k: int,
    min_similarity: float,
    document_types: Sequence[DocumentType] | None = None,
) -> RetrievalResult:
    """Return up to ``top_k`` of the candidate's chunks most similar to
    ``query`` whose similarity is at least ``min_similarity``, best first."""
    query = query.strip()
    if not query:
        raise ValueError("query must not be empty")
    if not 1 <= top_k <= MAX_TOP_K:
        raise ValueError(f"top_k must be between 1 and {MAX_TOP_K}")
    if not 0.0 <= min_similarity <= 1.0:
        raise ValueError("min_similarity must be between 0 and 1")

    # Embed first: the network call happens before any database work.
    query_vector = provider.embed_query(query)

    distance = DocumentChunk.embedding.cosine_distance(query_vector)
    statement = (
        select(
            DocumentChunk.id,
            DocumentChunk.chunk_index,
            DocumentChunk.text,
            DocumentChunk.page_number,
            DocumentChunk.heading,
            Document.id.label("document_id"),
            Document.title,
            Document.document_type,
            Document.file_name,
            distance.label("distance"),
        )
        .join(Document, DocumentChunk.document_id == Document.id)
        .where(
            Document.candidate_id == candidate_id,
            # Vectors from different models live in different spaces and must
            # never be compared (ADR-0006).
            Document.embedding_model == provider.model,
            Document.embedding_dimensions == provider.dimensions,
        )
        .order_by(distance)
        .limit(top_k)
    )
    if document_types:
        statement = statement.where(Document.document_type.in_(document_types))

    # With an HNSW index, PostgreSQL first collects ~ef_search nearest rows and
    # only then applies the WHERE filters, which can leave fewer than top_k
    # results (or none) once many candidates share the table. Iterative scan
    # keeps searching until enough rows pass the filters; strict_order keeps
    # results exactly ordered by distance. SET LOCAL lasts until this
    # transaction ends.
    session.execute(text("SET LOCAL hnsw.iterative_scan = strict_order"))
    rows = session.execute(statement).all()

    chunks = [
        RetrievedChunk(
            chunk_id=row.id,
            chunk_index=row.chunk_index,
            text=row.text,
            similarity=1.0 - float(row.distance),
            page_number=row.page_number,
            heading=row.heading,
            document_id=row.document_id,
            document_title=row.title,
            document_type=row.document_type,
            file_name=row.file_name,
        )
        for row in rows
    ]
    relevant = [chunk for chunk in chunks if chunk.similarity >= min_similarity]

    return RetrievalResult(
        query=query,
        top_k=top_k,
        min_similarity=min_similarity,
        embedding_model=provider.model,
        chunks=relevant,
    )
