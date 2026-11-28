"""Database access for ingested documents and their chunks.

Like all repositories, these functions never commit: the service decides
when a unit of work is complete (ADR-0002).
"""

import uuid

from sqlalchemy import delete, select
from sqlalchemy.orm import Session, selectinload

from portfolio_ai.models import Candidate, Document, DocumentChunk


def list_candidates(session: Session) -> list[Candidate]:
    return list(session.scalars(select(Candidate).order_by(Candidate.full_name)))


def get_candidate(session: Session, candidate_id: uuid.UUID) -> Candidate | None:
    return session.get(Candidate, candidate_id)


def get_document(
    session: Session, document_id: uuid.UUID, *, with_chunks: bool = False
) -> Document | None:
    statement = select(Document).where(Document.id == document_id)
    if with_chunks:
        statement = statement.options(selectinload(Document.chunks))
    return session.scalars(statement).one_or_none()


def list_documents(session: Session, candidate_id: uuid.UUID) -> list[Document]:
    return list(
        session.scalars(
            select(Document)
            .where(Document.candidate_id == candidate_id)
            .order_by(Document.created_at)
        )
    )


def find_document_by_checksum(
    session: Session, candidate_id: uuid.UUID, sha256: str
) -> Document | None:
    return session.scalars(
        select(Document).where(
            Document.candidate_id == candidate_id, Document.sha256 == sha256
        )
    ).one_or_none()


def delete_chunks(session: Session, document_id: uuid.UUID) -> None:
    """Delete all chunks of a document with one DELETE statement.

    A bulk DELETE is used instead of clearing ``document.chunks``: the ORM
    would load every old chunk (vectors included) first, and could insert the
    new chunks before deleting the old ones, colliding on the unique
    (document_id, chunk_index) constraint.
    """
    session.execute(
        delete(DocumentChunk).where(DocumentChunk.document_id == document_id)
    )
