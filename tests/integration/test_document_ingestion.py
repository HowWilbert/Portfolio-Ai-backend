"""Integration tests for storing documents, chunks and embeddings."""

from collections.abc import Callable, Sequence

import pytest
from sqlalchemy import func, select, text
from sqlalchemy.exc import DataError
from sqlalchemy.orm import Session

from portfolio_ai.ai.embeddings import EmbeddingProviderError, FakeEmbeddingProvider
from portfolio_ai.ai.embeddings.exceptions import EmbeddingDimensionMismatchError
from portfolio_ai.models import Candidate, Document, DocumentChunk
from portfolio_ai.models.enums import DocumentType
from portfolio_ai.repositories.candidate_profile import create_candidate_profile
from portfolio_ai.services.document_ingestion import (
    CandidateNotFoundError,
    DocumentAlreadyExistsError,
    DocumentNotFoundError,
    delete_document,
    file_checksum,
    ingest_document,
    replace_document_content,
)

PROJECTS = [
    "Network Security: built a phishing detection API with FastAPI and MLflow.",
    "Student Performance Predictor: Flask web app with scikit-learn models.",
]
LEADERSHIP = ["Placement Cell Representative: coordinated with recruiting companies."]


class FailingProvider(FakeEmbeddingProvider):
    def embed_documents(self, texts: Sequence[str]) -> list[list[float]]:
        raise EmbeddingProviderError()


class CountingProvider(FakeEmbeddingProvider):
    calls = 0

    def embed_documents(self, texts: Sequence[str]) -> list[list[float]]:
        CountingProvider.calls += 1
        return super().embed_documents(texts)


@pytest.fixture
def provider() -> FakeEmbeddingProvider:
    return FakeEmbeddingProvider(dimensions=1024)


@pytest.fixture
def settings(make_settings):
    return make_settings(embedding_provider="fake")


@pytest.fixture
def candidate(db_session: Session, sample_profile) -> Candidate:
    candidate = create_candidate_profile(db_session, sample_profile)
    db_session.commit()
    return candidate


@pytest.fixture
def ingest(db_session: Session, candidate: Candidate, settings, provider) -> Callable:
    """Ingest a PDF built from page texts; returns the Document."""

    def _ingest(content: bytes, **overrides) -> Document:
        arguments = {
            "candidate_id": candidate.id,
            "content": content,
            "file_name": "resume.pdf",
            "document_type": DocumentType.RESUME,
            "title": None,
            "settings": settings,
            "provider": provider,
        } | overrides
        return ingest_document(db_session, **arguments)

    return _ingest


def _count(session: Session, model) -> int:
    return session.scalar(select(func.count()).select_from(model))


# ---------- storing ----------
def test_ingest_stores_document_and_chunks(
    db_session: Session, ingest: Callable, make_pdf: Callable, candidate: Candidate
) -> None:
    content = make_pdf(["\n".join(PROJECTS), "\n".join(LEADERSHIP)])

    document = ingest(content)

    db_session.expunge_all()  # force a real reload from the database
    stored = db_session.get(Document, document.id)
    assert stored.candidate_id == candidate.id
    assert stored.title == "resume.pdf"  # defaults to the file name
    assert stored.document_type is DocumentType.RESUME
    assert stored.sha256 == file_checksum(content)
    assert stored.page_count == 2
    assert (stored.embedding_model, stored.embedding_dimensions) == (
        "fake-hashing",
        1024,
    )
    assert stored.chunk_count == 2  # one per page
    assert [c.page_number for c in stored.chunks] == [1, 2]
    assert [c.chunk_index for c in stored.chunks] == [0, 1]


def test_stored_vectors_read_back(
    db_session: Session, ingest: Callable, make_pdf: Callable, provider
) -> None:
    """Vectors survive the round trip. pgvector stores 32-bit floats, so
    values match to about 7 significant digits, not exactly."""
    document = ingest(make_pdf(["\n".join(PROJECTS)]))
    db_session.expunge_all()

    chunk = db_session.scalars(
        select(DocumentChunk).where(DocumentChunk.document_id == document.id)
    ).one()
    expected = provider.embed_documents([f"resume.pdf · page 1\n\n{chunk.text}"])[0]

    assert len(chunk.embedding) == 1024
    assert list(chunk.embedding) == pytest.approx(expected, rel=1e-6, abs=1e-7)


def test_cosine_similarity_search_in_sql(
    db_session: Session, ingest: Callable, make_pdf: Callable, provider
) -> None:
    """The query shape Milestone 7 will use: ORDER BY cosine distance."""
    ingest(make_pdf([PROJECTS[0], PROJECTS[1], LEADERSHIP[0]]))
    query = provider.embed_query("phishing detection API FastAPI")

    best = db_session.scalars(
        select(DocumentChunk)
        .order_by(DocumentChunk.embedding.cosine_distance(query))
        .limit(1)
    ).one()

    assert "Network Security" in best.text


def test_hnsw_index_can_serve_similarity_queries(
    db_session: Session, ingest: Callable, make_pdf: Callable, provider
) -> None:
    """With few rows PostgreSQL prefers scanning everything, so sequential
    scans are disabled here to prove the index matches the query shape."""
    ingest(make_pdf(PROJECTS))
    vector = str(provider.embed_query("FastAPI"))
    db_session.execute(text("SET LOCAL enable_seqscan = off"))

    plan = "\n".join(
        db_session.scalars(
            text(
                "EXPLAIN SELECT id FROM document_chunks "
                "ORDER BY embedding <=> CAST(:v AS vector) LIMIT 3"
            ),
            {"v": vector},
        )
    )

    assert "ix_document_chunks_embedding_hnsw" in plan


def test_database_rejects_vectors_of_wrong_length(
    db_session: Session, ingest: Callable, make_pdf: Callable
) -> None:
    document = ingest(make_pdf(["Hello"]))

    with pytest.raises(DataError, match="expected 1024 dimensions"):
        db_session.execute(
            text(
                "INSERT INTO document_chunks (document_id, chunk_index, text, "
                "token_count, embedding) VALUES (:d, 99, 'x', 1, '[1,2,3]')"
            ),
            {"d": document.id},
        )


# ---------- validation and failures ----------
def test_duplicate_file_is_rejected(
    db_session: Session, ingest: Callable, make_pdf: Callable
) -> None:
    content = make_pdf(["Same bytes"])
    first = ingest(content)

    with pytest.raises(DocumentAlreadyExistsError, match=str(first.id)):
        ingest(content, title="again")
    assert _count(db_session, Document) == 1


def test_same_file_for_another_candidate_is_allowed(
    db_session: Session, ingest: Callable, make_pdf: Callable, sample_profile_data
) -> None:
    from portfolio_ai.schemas.candidate_profile import CandidateProfileCreate

    sample_profile_data["full_name"] = "Another Candidate"
    other = create_candidate_profile(
        db_session, CandidateProfileCreate.model_validate(sample_profile_data)
    )
    content = make_pdf(["Shared certificate"])

    ingest(content)
    ingest(content, candidate_id=other.id)

    assert _count(db_session, Document) == 2


def test_unknown_candidate_is_rejected_before_embedding(
    ingest: Callable, make_pdf: Callable
) -> None:
    import uuid

    CountingProvider.calls = 0
    with pytest.raises(CandidateNotFoundError):
        ingest(
            make_pdf(["x"]),
            candidate_id=uuid.uuid4(),
            provider=CountingProvider(dimensions=1024),
        )
    assert CountingProvider.calls == 0  # no wasted embedding call


def test_embedding_failure_stores_nothing(
    db_session: Session, ingest: Callable, make_pdf: Callable
) -> None:
    with pytest.raises(EmbeddingProviderError):
        ingest(make_pdf(["x"]), provider=FailingProvider(dimensions=1024))

    assert _count(db_session, Document) == 0
    assert _count(db_session, DocumentChunk) == 0


def test_dimension_mismatch_is_refused_up_front(
    db_session: Session, ingest: Callable, make_pdf: Callable
) -> None:
    with pytest.raises(EmbeddingDimensionMismatchError, match="64-dimensional"):
        ingest(make_pdf(["x"]), provider=FakeEmbeddingProvider(dimensions=64))
    assert _count(db_session, Document) == 0


# ---------- replacing (re-ingestion) ----------
def test_replace_swaps_chunks_without_leaving_stale_ones(
    db_session: Session, ingest: Callable, make_pdf: Callable, settings, provider
) -> None:
    document = ingest(
        make_pdf(["Old version: worked with Java", "Old page two"]), title="My resume"
    )
    old_chunk_ids = {c.id for c in document.chunks}

    replaced = replace_document_content(
        db_session,
        document_id=document.id,
        content=make_pdf(["New version: worked with Python and FastAPI"]),
        file_name="resume-v2.pdf",
        settings=settings,
        provider=provider,
    )

    db_session.expunge_all()
    stored = db_session.get(Document, document.id)
    texts = [c.text for c in stored.chunks]
    assert replaced.id == document.id
    assert stored.title == "My resume"  # kept
    assert stored.file_name == "resume-v2.pdf"  # updated
    assert stored.chunk_count == 1
    assert texts == ["New version: worked with Python and FastAPI"]
    assert not any("Old" in t for t in texts)
    remaining_old = db_session.scalar(
        select(func.count()).where(DocumentChunk.id.in_(old_chunk_ids))
    )
    assert remaining_old == 0


def test_replace_with_same_file_reprocesses(
    db_session: Session, ingest: Callable, make_pdf: Callable, settings, provider
) -> None:
    content = make_pdf(["Same content"])
    document = ingest(content)

    replace_document_content(
        db_session,
        document_id=document.id,
        content=content,
        file_name="resume.pdf",
        settings=settings,
        provider=provider,
    )

    assert _count(db_session, DocumentChunk) == 1


def test_replace_with_another_documents_file_is_rejected(
    db_session: Session, ingest: Callable, make_pdf: Callable, settings, provider
) -> None:
    first = ingest(make_pdf(["First"]))
    second = ingest(make_pdf(["Second"]), file_name="other.pdf")

    with pytest.raises(DocumentAlreadyExistsError, match=str(first.id)):
        replace_document_content(
            db_session,
            document_id=second.id,
            content=make_pdf(["First"]),
            file_name="x.pdf",
            settings=settings,
            provider=provider,
        )


def test_failed_replacement_keeps_old_chunks(
    db_session: Session, ingest: Callable, make_pdf: Callable, settings
) -> None:
    document = ingest(make_pdf(["Original content"]))

    with pytest.raises(EmbeddingProviderError):
        replace_document_content(
            db_session,
            document_id=document.id,
            content=make_pdf(["Replacement"]),
            file_name="x.pdf",
            settings=settings,
            provider=FailingProvider(dimensions=1024),
        )

    db_session.expunge_all()
    assert [c.text for c in db_session.get(Document, document.id).chunks] == [
        "Original content"
    ]


def test_replace_unknown_document(
    db_session: Session, settings, provider, make_pdf: Callable
) -> None:
    import uuid

    with pytest.raises(DocumentNotFoundError):
        replace_document_content(
            db_session,
            document_id=uuid.uuid4(),
            content=make_pdf(["x"]),
            file_name="x.pdf",
            settings=settings,
            provider=provider,
        )


# ---------- deleting ----------
def test_delete_document_removes_chunks(
    db_session: Session, ingest: Callable, make_pdf: Callable
) -> None:
    document = ingest(make_pdf(PROJECTS))

    delete_document(db_session, document.id)

    assert _count(db_session, Document) == 0
    assert _count(db_session, DocumentChunk) == 0


def test_deleting_candidate_removes_documents_and_chunks(
    db_session: Session, ingest: Callable, make_pdf: Callable, candidate: Candidate
) -> None:
    ingest(make_pdf(PROJECTS))

    db_session.delete(candidate)
    db_session.flush()

    assert _count(db_session, Document) == 0
    assert _count(db_session, DocumentChunk) == 0
