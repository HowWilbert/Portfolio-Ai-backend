"""Document ingestion: extract -> chunk -> embed -> store (Milestone 6).

Order of operations matters:

1. Cheap checks first (candidate exists, not a duplicate), so we don't pay
   for an embedding call that would be rejected anyway.
2. **End the read transaction** before the slow part. Embedding calls an
   external API and can take seconds; holding a database transaction open
   meanwhile would tie up a connection and locks.
3. Extract, chunk and embed, with no transaction open.
4. Write everything in **one short transaction**. For a replacement, old
   chunks are deleted and new ones inserted together, so anyone searching
   sees the complete old version or the complete new one, never a mix or an
   empty document (no stale evidence; ADR-0007).

If anything fails before the commit, nothing is saved.
"""

import hashlib
import logging
import uuid
from dataclasses import dataclass

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from portfolio_ai.ai.embeddings import EmbeddingProvider
from portfolio_ai.ai.embeddings.exceptions import EmbeddingDimensionMismatchError
from portfolio_ai.core.config import Settings
from portfolio_ai.core.exceptions import ConflictError, NotFoundError
from portfolio_ai.ingestion.types import ExtractedDocument
from portfolio_ai.models import Document, DocumentChunk
from portfolio_ai.models.document import EMBEDDING_COLUMN_DIMENSIONS
from portfolio_ai.models.enums import DocumentType
from portfolio_ai.repositories import documents as repo
from portfolio_ai.services.document_extraction import extract_document
from portfolio_ai.services.document_processing import (
    EmbeddedChunk,
    chunk_extracted_document,
    embed_chunks,
)

logger = logging.getLogger(__name__)


class CandidateNotFoundError(NotFoundError):
    code = "candidate_not_found"
    default_message = "Candidate not found."


class DocumentNotFoundError(NotFoundError):
    code = "document_not_found"
    default_message = "Document not found."


class DocumentAlreadyExistsError(ConflictError):
    code = "document_already_exists"

    def __init__(self, existing_id: uuid.UUID | None = None) -> None:
        where = f" (document {existing_id})" if existing_id else ""
        super().__init__(
            f"This exact file has already been ingested for this candidate{where}."
        )


@dataclass(frozen=True, slots=True)
class _PreparedContent:
    extracted: ExtractedDocument
    embedded: list[EmbeddedChunk]


def file_checksum(content: bytes) -> str:
    """SHA-256 fingerprint of a file's bytes (identical files, identical hash)."""
    return hashlib.sha256(content).hexdigest()


def _check_embedding_configuration(provider: EmbeddingProvider) -> None:
    if provider.dimensions != EMBEDDING_COLUMN_DIMENSIONS:
        raise EmbeddingDimensionMismatchError(
            f"The embedding provider produces {provider.dimensions}-dimensional "
            f"vectors, but the database stores {EMBEDDING_COLUMN_DIMENSIONS}. "
            "Check EMBEDDING_DIMENSIONS (changing it requires a migration)."
        )


def _prepare(
    content: bytes,
    file_name: str | None,
    settings: Settings,
    provider: EmbeddingProvider,
) -> _PreparedContent:
    """The slow, transaction-free part: extract, chunk, embed."""
    extracted = extract_document(content, file_name, settings)
    chunks = chunk_extracted_document(extracted, settings)
    return _PreparedContent(extracted, embed_chunks(extracted, chunks, provider))


def _chunk_rows(prepared: _PreparedContent) -> list[DocumentChunk]:
    return [
        DocumentChunk(
            chunk_index=item.chunk.index,
            text=item.chunk.text,
            token_count=item.chunk.token_count,
            page_number=item.chunk.page_number,
            heading=item.chunk.heading,
            embedding=item.vector,
        )
        for item in prepared.embedded
    ]


def _apply_content(
    document: Document,
    prepared: _PreparedContent,
    sha256: str,
    provider: EmbeddingProvider,
) -> None:
    """Copy the extracted file's facts onto the document row."""
    extracted = prepared.extracted
    document.file_name = extracted.file_name
    document.file_type = extracted.file_type
    document.size_bytes = extracted.size_bytes
    document.page_count = extracted.page_count
    document.character_count = extracted.character_count
    document.sha256 = sha256
    document.embedding_model = provider.model
    document.embedding_dimensions = provider.dimensions


def _commit_or_conflict(session: Session, candidate_id: uuid.UUID, sha256: str) -> None:
    """Commit; if another request ingested the same file in the meantime, the
    unique (candidate_id, sha256) constraint fires and we report a conflict."""
    try:
        session.commit()
    except IntegrityError as exc:
        session.rollback()
        if "uq_documents_candidate_sha256" in str(exc.orig):
            existing = repo.find_document_by_checksum(session, candidate_id, sha256)
            raise DocumentAlreadyExistsError(existing.id if existing else None) from exc
        raise


def ingest_document(
    session: Session,
    *,
    candidate_id: uuid.UUID,
    content: bytes,
    file_name: str | None,
    document_type: DocumentType,
    title: str | None,
    settings: Settings,
    provider: EmbeddingProvider,
) -> Document:
    """Ingest a new document for a candidate and return the stored row."""
    _check_embedding_configuration(provider)

    # 1. Cheap checks.
    if repo.get_candidate(session, candidate_id) is None:
        raise CandidateNotFoundError()
    sha256 = file_checksum(content)
    existing = repo.find_document_by_checksum(session, candidate_id, sha256)
    if existing is not None:
        raise DocumentAlreadyExistsError(existing.id)
    session.commit()  # 2. end the read transaction before the slow part

    # 3. Slow part, no transaction open.
    prepared = _prepare(content, file_name, settings, provider)

    # 4. One short write transaction.
    document = Document(
        candidate_id=candidate_id,
        title=(title or "").strip() or prepared.extracted.file_name,
        document_type=document_type,
    )
    _apply_content(document, prepared, sha256, provider)
    document.chunks = _chunk_rows(prepared)
    session.add(document)
    _commit_or_conflict(session, candidate_id, sha256)

    logger.info(
        "Ingested document %s for candidate %s: %d chunks, model=%s",
        document.id,
        candidate_id,
        len(prepared.embedded),
        provider.model,
    )
    return document


def replace_document_content(
    session: Session,
    *,
    document_id: uuid.UUID,
    content: bytes,
    file_name: str | None,
    settings: Settings,
    provider: EmbeddingProvider,
) -> Document:
    """Re-ingest a document from a new (or the same) file, replacing its chunks
    atomically. Uploading the identical file re-processes it, e.g. after a
    change of chunk settings or embedding model."""
    _check_embedding_configuration(provider)

    document = repo.get_document(session, document_id)
    if document is None:
        raise DocumentNotFoundError()
    sha256 = file_checksum(content)
    other = repo.find_document_by_checksum(session, document.candidate_id, sha256)
    if other is not None and other.id != document.id:
        raise DocumentAlreadyExistsError(other.id)
    session.commit()  # end the read transaction before the slow part

    prepared = _prepare(content, file_name, settings, provider)

    # One transaction: delete old chunks, update the document, insert new ones.
    repo.delete_chunks(session, document.id)
    # The in-memory chunks list (if it was loaded) still points at the rows
    # just deleted. Forget it, so the next access reloads from the database
    # (now empty for this document) instead of re-saving deleted objects.
    session.expire(document, ["chunks"])
    _apply_content(document, prepared, sha256, provider)
    new_chunks = _chunk_rows(prepared)
    document.chunks = new_chunks
    _commit_or_conflict(session, document.candidate_id, sha256)
    session.refresh(document)  # reload the recomputed chunk_count

    logger.info(
        "Replaced content of document %s: %d chunks", document.id, len(new_chunks)
    )
    return document


def delete_document(session: Session, document_id: uuid.UUID) -> None:
    """Delete a document; its chunks are removed by ON DELETE CASCADE."""
    document = repo.get_document(session, document_id)
    if document is None:
        raise DocumentNotFoundError()
    session.delete(document)
    session.commit()
