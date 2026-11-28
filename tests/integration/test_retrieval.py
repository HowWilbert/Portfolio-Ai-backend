"""Integration tests for retrieval mechanics (fake embeddings, test database).

These check *how* retrieval behaves: ordering, limits, threshold and filters.
Retrieval *quality* with real embeddings is measured separately by the opt-in
live evaluation (tests/live/test_retrieval_quality.py).
"""

import math
import uuid
from collections.abc import Callable

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from portfolio_ai.ai.embeddings import FakeEmbeddingProvider
from portfolio_ai.ai.retrieval import retrieve_chunks
from portfolio_ai.models import Candidate
from portfolio_ai.models.enums import DocumentType
from portfolio_ai.repositories.candidate_profile import create_candidate_profile
from portfolio_ai.schemas.candidate_profile import CandidateProfileCreate
from portfolio_ai.services.document_ingestion import ingest_document

PAGES = [
    "Built a phishing detection API with FastAPI and MLflow.",
    "Organised table tennis tournaments as club secretary.",
    "Analysed hospital readmission data with SQL and Power BI.",
]


class OtherModelProvider(FakeEmbeddingProvider):
    """Same vectors as the fake provider, but reports a different model name."""

    def __init__(self) -> None:
        super().__init__(dimensions=1024, model="some-other-model")


@pytest.fixture
def provider() -> FakeEmbeddingProvider:
    return FakeEmbeddingProvider(dimensions=1024)


@pytest.fixture
def make_candidate(db_session: Session, sample_profile_data: dict) -> Callable:
    def _make(name: str) -> Candidate:
        data = sample_profile_data | {"full_name": name}
        candidate = create_candidate_profile(
            db_session, CandidateProfileCreate.model_validate(data)
        )
        db_session.commit()
        return candidate

    return _make


@pytest.fixture
def ingest(db_session: Session, make_settings, provider) -> Callable:
    settings = make_settings(embedding_provider="fake")

    def _ingest(candidate: Candidate, content: bytes, **overrides):
        arguments = {
            "candidate_id": candidate.id,
            "content": content,
            "file_name": "resume.pdf",
            "document_type": DocumentType.RESUME,
            "title": "Resume",
            "settings": settings,
            "provider": provider,
        } | overrides
        return ingest_document(db_session, **arguments)

    return _ingest


@pytest.fixture
def candidate(make_candidate: Callable, ingest: Callable, make_pdf: Callable):
    candidate = make_candidate("Jordan Sample")
    ingest(candidate, make_pdf(PAGES))
    return candidate


@pytest.fixture
def search(db_session: Session, provider) -> Callable:
    def _search(candidate: Candidate, query: str, **overrides):
        arguments = {
            "candidate_id": candidate.id,
            "query": query,
            "provider": provider,
            "top_k": 5,
            "min_similarity": 0.0,
        } | overrides
        return retrieve_chunks(db_session, **arguments)

    return _search


def test_most_similar_chunk_comes_first(search: Callable, candidate) -> None:
    result = search(candidate, "phishing detection API")

    assert "phishing" in result.chunks[0].text
    similarities = [c.similarity for c in result.chunks]
    assert similarities == sorted(similarities, reverse=True)
    assert all(-1.0 <= s <= 1.0 for s in similarities)


def test_similarity_is_one_minus_cosine_distance(
    search: Callable, candidate, provider
) -> None:
    result = search(candidate, "hospital readmission SQL")
    top = result.chunks[0]

    query = provider.embed_query("hospital readmission SQL")
    chunk = provider.embed_documents(
        [f"resume.pdf · page {top.page_number}\n\n{top.text}"]
    )[0]
    expected = sum(a * b for a, b in zip(query, chunk, strict=True))  # unit vectors

    assert math.isclose(top.similarity, expected, abs_tol=1e-5)


def test_results_carry_source_metadata(search: Callable, candidate) -> None:
    top = search(candidate, "table tennis").chunks[0]

    assert top.page_number == 2
    assert top.document_title == "Resume"
    assert top.document_type is DocumentType.RESUME
    assert top.file_name == "resume.pdf"


def test_top_k_limits_results(search: Callable, candidate) -> None:
    assert len(search(candidate, "data", top_k=2).chunks) == 2


def test_threshold_removes_weak_matches(search: Callable, candidate) -> None:
    everything = search(candidate, "phishing detection API", min_similarity=0.0)
    strict = search(candidate, "phishing detection API", min_similarity=0.99)

    assert len(everything.chunks) == 3
    assert strict.chunks == []  # nothing is that similar: "nothing relevant found"


def test_unrelated_query_with_threshold_returns_nothing(
    search: Callable, candidate
) -> None:
    # The fake provider shares no words with this query, so similarity is ~0.
    assert search(candidate, "kubernetes helm", min_similarity=0.1).chunks == []


def test_only_the_requested_candidates_chunks_are_searched(
    search: Callable,
    candidate,
    make_candidate: Callable,
    ingest: Callable,
    make_pdf: Callable,
) -> None:
    other = make_candidate("Other Person")
    ingest(other, make_pdf(["Phishing detection API expert with FastAPI."]))

    results = search(candidate, "phishing detection API FastAPI").chunks

    assert results
    assert all("expert" not in c.text for c in results)


def test_vectors_from_other_models_are_ignored(
    search: Callable, candidate, ingest: Callable, make_pdf: Callable
) -> None:
    ingest(
        candidate,
        make_pdf(["Phishing detection with another model."]),
        file_name="old.pdf",
        provider=OtherModelProvider(),
    )

    results = search(candidate, "phishing detection").chunks

    assert all(c.file_name == "resume.pdf" for c in results)


def test_document_type_filter(
    search: Callable, candidate, ingest: Callable, make_pdf: Callable
) -> None:
    ingest(
        candidate,
        make_pdf(["Certified in data analysis."]),
        file_name="cert.pdf",
        document_type=DocumentType.CERTIFICATE,
    )

    certificates = search(
        candidate, "data analysis", document_types=[DocumentType.CERTIFICATE]
    ).chunks

    assert [c.file_name for c in certificates] == ["cert.pdf"]


def test_candidate_without_documents_gets_no_results(
    search: Callable, make_candidate: Callable
) -> None:
    assert search(make_candidate("Empty Profile"), "anything").chunks == []


def test_unknown_candidate_gets_no_results(search: Callable, candidate) -> None:
    ghost = Candidate(id=uuid.uuid4(), full_name="Ghost")

    assert search(ghost, "phishing").chunks == []


def test_iterative_index_scan_is_enabled(
    db_session: Session, search: Callable, candidate
) -> None:
    search(candidate, "phishing")

    assert (
        db_session.execute(text("SHOW hnsw.iterative_scan")).scalar() == "strict_order"
    )


@pytest.mark.parametrize(
    ("overrides", "message"),
    [
        ({"query": "   "}, "query must not be empty"),
        ({"top_k": 0}, "top_k must be between"),
        ({"top_k": 21}, "top_k must be between"),
        ({"min_similarity": 1.5}, "min_similarity must be between"),
    ],
)
def test_invalid_arguments(search: Callable, candidate, overrides, message) -> None:
    query = overrides.pop("query", "phishing")
    with pytest.raises(ValueError, match=message):
        search(candidate, query, **overrides)
