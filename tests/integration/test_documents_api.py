"""Integration tests for the document storage endpoints (Milestone 6).

Requests go through the full HTTP stack; the database session is replaced by
the test's rolled-back session, and embeddings use the fake provider.
"""

import uuid
from collections.abc import Callable, Iterator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from portfolio_ai.db.session import get_db_session
from portfolio_ai.main import create_app
from portfolio_ai.models import Candidate, Document
from portfolio_ai.repositories.candidate_profile import create_candidate_profile

AUTH = {"X-Admin-API-Key": "test-admin-key-0123456789abcdefghijkl"}
PDF = "application/pdf"


@pytest.fixture
def candidate(db_session: Session, sample_profile) -> Candidate:
    candidate = create_candidate_profile(db_session, sample_profile)
    db_session.commit()
    return candidate


@pytest.fixture
def make_api(make_settings: Callable, db_session: Session) -> Iterator[Callable]:
    clients: list[TestClient] = []

    def _make(**overrides) -> TestClient:
        settings = make_settings(**({"embedding_provider": "fake"} | overrides))
        app = create_app(settings)
        app.dependency_overrides[get_db_session] = lambda: db_session
        client = TestClient(app)
        clients.append(client)
        return client

    yield _make
    for client in clients:
        client.close()


@pytest.fixture
def api(make_api: Callable) -> TestClient:
    return make_api()


def _upload(api: TestClient, candidate_id, content: bytes, **form) -> object:
    return api.post(
        f"/api/v1/admin/candidates/{candidate_id}/documents",
        headers=AUTH,
        files={"file": ("resume.pdf", content, PDF)},
        data=form,
    )


def _error_code(response) -> str:
    return response.json()["error"]["code"]


def test_list_candidates(api: TestClient, candidate: Candidate) -> None:
    response = api.get("/api/v1/admin/candidates", headers=AUTH)

    assert response.status_code == 200
    assert response.json() == [{"id": str(candidate.id), "full_name": "Jordan Sample"}]


def test_document_lifecycle(
    api: TestClient, candidate: Candidate, make_pdf: Callable
) -> None:
    # Create
    created = _upload(
        api,
        candidate.id,
        make_pdf(["Skills: Python", "Projects"]),
        document_type="resume",
        title="Main resume",
    )
    assert created.status_code == 201
    document = created.json()
    assert document["title"] == "Main resume"
    assert document["document_type"] == "resume"
    assert document["chunk_count"] == 2
    assert document["embedding_model"] == "fake-hashing"
    assert document["embedding_dimensions"] == 1024
    document_id = document["id"]

    # List
    listed = api.get(f"/api/v1/admin/candidates/{candidate.id}/documents", headers=AUTH)
    assert [d["id"] for d in listed.json()] == [document_id]

    # Detail: chunks with text and location, never vectors
    detail = api.get(f"/api/v1/admin/documents/{document_id}", headers=AUTH).json()
    assert [c["page_number"] for c in detail["chunks"]] == [1, 2]
    assert "embedding" not in detail["chunks"][0]

    # Replace
    replaced = api.put(
        f"/api/v1/admin/documents/{document_id}",
        headers=AUTH,
        files={"file": ("resume-v2.pdf", make_pdf(["Updated skills"]), PDF)},
    )
    assert replaced.status_code == 200
    assert replaced.json()["id"] == document_id
    assert replaced.json()["chunk_count"] == 1
    assert replaced.json()["title"] == "Main resume"

    # Delete
    deleted = api.delete(f"/api/v1/admin/documents/{document_id}", headers=AUTH)
    assert deleted.status_code == 204
    gone = api.get(f"/api/v1/admin/documents/{document_id}", headers=AUTH)
    assert (gone.status_code, _error_code(gone)) == (404, "document_not_found")


def test_title_defaults_to_file_name(
    api: TestClient, candidate: Candidate, make_pdf: Callable
) -> None:
    response = _upload(api, candidate.id, make_pdf(["x"]))

    assert response.json()["title"] == "resume.pdf"
    assert response.json()["document_type"] == "other"


def test_duplicate_upload_is_conflict(
    api: TestClient, candidate: Candidate, make_pdf: Callable
) -> None:
    content = make_pdf(["Same"])
    _upload(api, candidate.id, content)

    response = _upload(api, candidate.id, content)

    assert (response.status_code, _error_code(response)) == (
        409,
        "document_already_exists",
    )


def test_unknown_candidate(api: TestClient, make_pdf: Callable) -> None:
    response = _upload(api, uuid.uuid4(), make_pdf(["x"]))

    assert (response.status_code, _error_code(response)) == (404, "candidate_not_found")


def test_invalid_document_type(
    api: TestClient, candidate: Candidate, make_pdf: Callable
) -> None:
    response = _upload(api, candidate.id, make_pdf(["x"]), document_type="selfie")

    assert (response.status_code, _error_code(response)) == (422, "validation_error")


def test_invalid_document_id_format(api: TestClient) -> None:
    response = api.get("/api/v1/admin/documents/not-a-uuid", headers=AUTH)

    assert (response.status_code, _error_code(response)) == (422, "validation_error")


def test_admin_key_required(api: TestClient, candidate: Candidate) -> None:
    response = api.get("/api/v1/admin/candidates")

    assert (response.status_code, _error_code(response)) == (401, "invalid_admin_key")


def test_missing_embedding_key_stores_nothing(
    make_api: Callable, candidate: Candidate, make_pdf: Callable, db_session: Session
) -> None:
    api = make_api(embedding_provider="voyage", voyage_api_key=None)

    response = _upload(api, candidate.id, make_pdf(["x"]))

    assert (response.status_code, _error_code(response)) == (
        503,
        "embedding_not_configured",
    )
    assert db_session.scalar(select(func.count()).select_from(Document)) == 0


def test_dimension_mismatch_is_reported(
    make_api: Callable, candidate: Candidate, make_pdf: Callable
) -> None:
    api = make_api(embedding_dimensions=64)

    response = _upload(api, candidate.id, make_pdf(["x"]))

    assert (response.status_code, _error_code(response)) == (
        503,
        "embedding_configuration_error",
    )


# ---------- semantic search (Milestone 7) ----------
def _search(api: TestClient, candidate_id, **body) -> object:
    return api.post(
        f"/api/v1/admin/candidates/{candidate_id}/search", headers=AUTH, json=body
    )


@pytest.fixture
def searchable(api: TestClient, candidate: Candidate, make_pdf: Callable) -> Candidate:
    pages = [
        "Built a phishing detection API with FastAPI and MLflow.",
        "Organised table tennis tournaments as club secretary.",
    ]
    _upload(api, candidate.id, make_pdf(pages), document_type="resume")
    return candidate


def test_search_returns_best_match_first(api: TestClient, searchable) -> None:
    response = _search(api, searchable.id, query="phishing detection API")

    assert response.status_code == 200
    body = response.json()
    assert body["query"] == "phishing detection API"
    assert body["top_k"] == 5  # default from settings
    assert body["embedding_model"] == "fake-hashing"
    top = body["chunks"][0]
    assert "phishing" in top["text"]
    assert top["page_number"] == 1
    assert top["document_type"] == "resume"


def test_search_threshold_can_return_nothing(api: TestClient, searchable) -> None:
    response = _search(api, searchable.id, query="phishing", min_similarity=0.99)

    assert response.status_code == 200
    assert response.json()["chunks"] == []


def test_search_document_type_filter(api: TestClient, searchable) -> None:
    response = _search(
        api, searchable.id, query="phishing", document_types=["certificate"]
    )

    assert response.json()["chunks"] == []


def test_search_unknown_candidate(api: TestClient) -> None:
    response = _search(api, uuid.uuid4(), query="anything")

    assert (response.status_code, _error_code(response)) == (404, "candidate_not_found")


@pytest.mark.parametrize(
    "body",
    [
        {"query": ""},
        {"query": "   "},
        {"query": "x", "top_k": 21},
        {"query": "x", "min_similarity": 2},
        {"query": "x", "unexpected": True},
    ],
)
def test_search_invalid_requests(api: TestClient, searchable, body: dict) -> None:
    response = _search(api, searchable.id, **body)

    assert (response.status_code, _error_code(response)) == (422, "validation_error")


# ---------- grounded answers (Milestone 8) ----------
def _ask(api: TestClient, candidate_id, question: str) -> object:
    return api.post(
        f"/api/v1/admin/candidates/{candidate_id}/ask",
        headers=AUTH,
        json={"question": question},
    )


def test_ask_returns_verified_answer(
    make_api: Callable, searchable, monkeypatch
) -> None:
    from portfolio_ai.ai.llm import FakeLLMProvider
    from portfolio_ai.api.v1 import admin_candidates

    def responder(system, user):
        return {
            "status": "partially_answered",
            "answer": "FastAPI appears only in a personal project.",
            "evidence": [{"source_id": "D1", "quote": "phishing detection API"}],
        }

    monkeypatch.setattr(
        admin_candidates, "get_llm_provider", lambda s: FakeLLMProvider(responder)
    )
    api = make_api(llm_provider="fake", retrieval_min_similarity=0.0)

    response = _ask(api, searchable.id, "phishing detection API?")

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "partially_answered"
    assert body["prompt_version"].startswith("grounded-answer-")
    evidence = body["evidence"][0]
    assert evidence["kind"] == "document"
    assert evidence["document_title"] == "resume.pdf"
    assert evidence["page_number"] == 1
    assert body["rejected_evidence_count"] == 0


def test_ask_unknown_candidate(make_api: Callable) -> None:
    api = make_api(llm_provider="fake")

    response = _ask(api, uuid.uuid4(), "Anything?")

    assert (response.status_code, _error_code(response)) == (404, "candidate_not_found")


def test_ask_empty_question(make_api: Callable, candidate: Candidate) -> None:
    response = _ask(make_api(llm_provider="fake"), candidate.id, "   ")

    assert (response.status_code, _error_code(response)) == (422, "validation_error")


def test_ask_without_llm_key(make_api: Callable, searchable) -> None:
    api = make_api(llm_provider="groq", groq_api_key=None)

    response = _ask(api, searchable.id, "Anything?")

    assert (response.status_code, _error_code(response)) == (503, "llm_not_configured")


def test_ask_rate_limited(make_api: Callable, searchable, monkeypatch) -> None:
    from portfolio_ai.ai.llm import FakeLLMProvider, LLMRateLimitedError
    from portfolio_ai.api.v1 import admin_candidates

    def responder(system, user):
        raise LLMRateLimitedError()

    monkeypatch.setattr(
        admin_candidates, "get_llm_provider", lambda s: FakeLLMProvider(responder)
    )

    response = _ask(make_api(llm_provider="fake"), searchable.id, "Anything?")

    assert (response.status_code, _error_code(response)) == (503, "llm_rate_limited")
