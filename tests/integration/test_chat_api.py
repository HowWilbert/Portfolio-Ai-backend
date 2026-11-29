"""Integration tests for the public chat endpoint: POST /api/v1/chat.

Full HTTP stack with the test database, fake embeddings and a scripted fake
LLM. Checks the public contract, hidden internals, rate limits, CORS and
error mapping.
"""

import uuid
from collections.abc import Callable, Iterator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from portfolio_ai.ai.llm import FakeLLMProvider, LLMRateLimitedError
from portfolio_ai.api.v1 import chat as chat_module
from portfolio_ai.db.session import get_db_session
from portfolio_ai.main import create_app
from portfolio_ai.models import Candidate
from portfolio_ai.models.enums import DocumentType
from portfolio_ai.repositories.candidate_profile import create_candidate_profile
from portfolio_ai.services.answering import UNVERIFIED_MESSAGE
from portfolio_ai.services.document_ingestion import ingest_document

URL = "/api/v1/chat"
ORIGIN = "https://portfolio-ai.example.com"


def _answer_with_evidence(system: str, user: str) -> dict:
    return {
        "status": "partially_answered",
        "answer": "FastAPI appears only in a personal project.",
        "evidence": [
            {"source_id": "D1", "quote": "phishing detection API with FastAPI"},
            {"source_id": "P1", "quote": "Name: Jordan Sample"},
        ],
    }


@pytest.fixture
def candidate(
    db_session: Session, sample_profile, make_settings, make_pdf: Callable
) -> Candidate:
    from portfolio_ai.ai.embeddings import FakeEmbeddingProvider

    candidate = create_candidate_profile(db_session, sample_profile)
    db_session.commit()
    ingest_document(
        db_session,
        candidate_id=candidate.id,
        content=make_pdf(["Built a phishing detection API with FastAPI and MLflow."]),
        file_name="resume.pdf",
        document_type=DocumentType.RESUME,
        title="Resume (AI Engineer)",
        settings=make_settings(embedding_provider="fake"),
        provider=FakeEmbeddingProvider(dimensions=1024),
    )
    return candidate


@pytest.fixture
def make_chat(make_settings, db_session, monkeypatch) -> Iterator[Callable]:
    clients: list[TestClient] = []

    def _make(responder=_answer_with_evidence, **overrides) -> TestClient:
        settings = make_settings(
            **(
                {
                    "embedding_provider": "fake",
                    "llm_provider": "fake",
                    "retrieval_min_similarity": 0.0,
                }
                | overrides
            )
        )
        monkeypatch.setattr(
            chat_module, "get_llm_provider", lambda s: FakeLLMProvider(responder)
        )
        app = create_app(settings)
        app.dependency_overrides[get_db_session] = lambda: db_session
        client = TestClient(app)
        clients.append(client)
        return client

    yield _make
    for client in clients:
        client.close()


def _ask(client: TestClient, message: str, **extra) -> object:
    return client.post(URL, json={"message": message, **extra})


# ---------- contract ----------
def test_answer_with_sources(make_chat: Callable, candidate: Candidate) -> None:
    client = make_chat(public_candidate_id=candidate.id)

    response = _ask(client, "Professional FastAPI?")

    assert response.status_code == 200
    body = response.json()
    assert set(body) == {"answer", "status", "sources"}
    assert body["status"] == "partially_answered"
    assert body["answer"] == "FastAPI appears only in a personal project."
    document, profile = sorted(body["sources"], key=lambda s: s["type"])
    assert document == {
        "type": "document",
        "title": "Resume (AI Engineer)",
        "location": "page 1",
        "quote": "phishing detection API with FastAPI",
    }
    assert profile == {
        "type": "profile",
        "title": "Candidate overview",
        "location": None,
        "quote": "Name: Jordan Sample",
    }


def test_internal_details_are_not_exposed(make_chat: Callable, candidate) -> None:
    body_text = _ask(make_chat(public_candidate_id=candidate.id), "q").text

    for internal in (
        str(candidate.id),
        "record_id",
        "document_id",
        "chunk",
        "prompt_version",
        "fake-llm",
        "rejected",
        "source_id",
    ):
        assert internal not in body_text


def test_unverified_answer_has_safe_message_and_no_sources(
    make_chat: Callable, candidate
) -> None:
    def fabricate(system, user):
        return {
            "status": "answered",
            "answer": "10 years of Kubernetes.",
            "evidence": [{"source_id": "D1", "quote": "10 years of Kubernetes"}],
        }

    body = _ask(make_chat(fabricate, public_candidate_id=candidate.id), "q").json()

    assert body == {"answer": UNVERIFIED_MESSAGE, "status": "unverified", "sources": []}


def test_not_found(make_chat: Callable, candidate) -> None:
    def not_found(system, user):
        return {
            "status": "not_found",
            "answer": "The profile does not mention Kubernetes.",
            "evidence": [],
        }

    body = _ask(make_chat(not_found, public_candidate_id=candidate.id), "q").json()

    assert body["status"] == "not_found"
    assert body["sources"] == []


def test_no_admin_key_needed(make_chat: Callable, candidate) -> None:
    client = make_chat(public_candidate_id=candidate.id, admin_api_key=None)

    assert _ask(client, "q").status_code == 200


# ---------- validation ----------
@pytest.mark.parametrize(
    "body",
    [
        {},
        {"message": ""},
        {"message": "   "},
        {"message": "x" * 1001},
        {"message": "q", "candidate_id": "x"},
    ],
)
def test_invalid_requests(make_chat: Callable, candidate, body: dict) -> None:
    response = make_chat(public_candidate_id=candidate.id).post(URL, json=body)

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"


# ---------- configuration ----------
def test_chat_unavailable_without_public_candidate(make_chat: Callable) -> None:
    response = _ask(make_chat(public_candidate_id=None), "q")

    assert response.status_code == 503
    assert response.json()["error"]["code"] == "chat_unavailable"


def test_unknown_public_candidate_does_not_leak_ids(make_chat: Callable) -> None:
    missing = uuid.uuid4()

    response = _ask(make_chat(public_candidate_id=missing), "q")

    assert response.status_code == 503
    assert response.json()["error"]["code"] == "chat_unavailable"
    assert str(missing) not in response.text


# ---------- rate limiting ----------
def test_per_visitor_limit_returns_429_with_retry_after(
    make_chat: Callable, candidate
) -> None:
    client = make_chat(
        public_candidate_id=candidate.id,
        chat_rate_limit_per_minute=2,
        chat_global_rate_limit_per_minute=10,
    )

    assert _ask(client, "one").status_code == 200
    assert _ask(client, "two").status_code == 200
    response = _ask(client, "three")

    assert response.status_code == 429
    assert response.json()["error"]["code"] == "rate_limited"
    assert 1 <= int(response.headers["retry-after"]) <= 60


def test_global_limit(make_chat: Callable, candidate) -> None:
    client = make_chat(
        public_candidate_id=candidate.id,
        chat_rate_limit_per_minute=10,
        chat_global_rate_limit_per_minute=1,
    )

    _ask(client, "one")

    assert _ask(client, "two").status_code == 429


def test_invalid_requests_do_not_use_quota(make_chat: Callable, candidate) -> None:
    client = make_chat(
        public_candidate_id=candidate.id,
        chat_rate_limit_per_minute=1,
        chat_global_rate_limit_per_minute=10,
    )

    for _ in range(3):
        client.post(URL, json={"message": ""})

    assert _ask(client, "valid").status_code == 200


def test_llm_rate_limit_maps_to_503_with_retry_after(
    make_chat: Callable, candidate
) -> None:
    def busy(system, user):
        raise LLMRateLimitedError()

    response = _ask(make_chat(busy, public_candidate_id=candidate.id), "q")

    assert response.status_code == 503
    assert response.json()["error"]["code"] == "llm_rate_limited"
    assert response.headers["retry-after"] == "60"


# ---------- CORS ----------
def test_cors_allows_configured_origin(make_chat: Callable, candidate) -> None:
    client = make_chat(public_candidate_id=candidate.id, cors_allowed_origins=ORIGIN)

    preflight = client.options(
        URL,
        headers={
            "Origin": ORIGIN,
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "content-type",
        },
    )
    response = client.post(URL, json={"message": "q"}, headers={"Origin": ORIGIN})

    assert preflight.status_code == 200
    assert preflight.headers["access-control-allow-origin"] == ORIGIN
    assert response.headers["access-control-allow-origin"] == ORIGIN


def test_cors_rejects_other_origins(make_chat: Callable, candidate) -> None:
    client = make_chat(public_candidate_id=candidate.id, cors_allowed_origins=ORIGIN)

    response = client.post(
        URL, json={"message": "q"}, headers={"Origin": "https://evil.example"}
    )

    assert "access-control-allow-origin" not in response.headers


def test_cors_does_not_allow_admin_key_header(make_chat: Callable, candidate) -> None:
    client = make_chat(public_candidate_id=candidate.id, cors_allowed_origins=ORIGIN)

    preflight = client.options(
        "/api/v1/admin/candidates",
        headers={
            "Origin": ORIGIN,
            "Access-Control-Request-Method": "GET",
            "Access-Control-Request-Headers": "x-admin-api-key",
        },
    )

    assert preflight.status_code == 400  # header not allowed: browser blocks it


def test_no_cors_headers_when_not_configured(make_chat: Callable, candidate) -> None:
    response = make_chat(public_candidate_id=candidate.id).post(
        URL, json={"message": "q"}, headers={"Origin": ORIGIN}
    )

    assert "access-control-allow-origin" not in response.headers
