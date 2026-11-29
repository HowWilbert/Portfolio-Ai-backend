"""Integration tests for the answer service: retrieval + profile + LLM + verification.

Uses the test database, the fake embedding provider and a scripted fake LLM,
so they check the wiring and safety logic without any network calls.
"""

import re
import uuid
from collections.abc import Callable
from datetime import date

import pytest
from sqlalchemy.orm import Session

from portfolio_ai.ai.embeddings import FakeEmbeddingProvider
from portfolio_ai.ai.llm import FakeLLMProvider
from portfolio_ai.ai.prompts.grounded_answer import PROMPT_VERSION, SYSTEM_PROMPT
from portfolio_ai.models import Candidate
from portfolio_ai.models.enums import DocumentType
from portfolio_ai.repositories.candidate_profile import create_candidate_profile
from portfolio_ai.services.answering import UNVERIFIED_MESSAGE, answer_question
from portfolio_ai.services.document_ingestion import (
    CandidateNotFoundError,
    ingest_document,
)

TODAY = date(2026, 11, 29)


@pytest.fixture
def embeddings() -> FakeEmbeddingProvider:
    return FakeEmbeddingProvider(dimensions=1024)


@pytest.fixture
def settings(make_settings):
    return make_settings(
        embedding_provider="fake", llm_provider="fake", retrieval_min_similarity=0.0
    )


@pytest.fixture
def candidate(
    db_session: Session, sample_profile, settings, embeddings, make_pdf: Callable
) -> Candidate:
    candidate = create_candidate_profile(db_session, sample_profile)
    db_session.commit()
    ingest_document(
        db_session,
        candidate_id=candidate.id,
        content=make_pdf(["Built a phishing detection API with FastAPI and MLflow."]),
        file_name="resume.pdf",
        document_type=DocumentType.RESUME,
        title="Resume",
        settings=settings,
        provider=embeddings,
    )
    return candidate


def _ask(db_session, candidate_id, question, settings, embeddings, llm):
    return answer_question(
        db_session,
        candidate_id=candidate_id,
        question=question,
        settings=settings,
        embedding_provider=embeddings,
        llm_provider=llm,
        today=TODAY,
    )


def _source_ids(user_message: str) -> list[str]:
    return re.findall(r'<source id="([PD]\d+)"', user_message)


def test_context_contains_profile_facts_and_retrieved_passages(
    db_session, candidate, settings, embeddings
) -> None:
    llm = FakeLLMProvider()

    result = _ask(
        db_session, candidate.id, "FastAPI experience?", settings, embeddings, llm
    )

    call = llm.calls[0]
    ids = _source_ids(call.user)
    assert call.system == SYSTEM_PROMPT
    assert call.schema_name == "grounded_answer"
    assert ids[0] == "P1" and "D1" in ids
    assert "Project (Personal project): Network Intrusion Detection API" in call.user
    assert "phishing detection API" in call.user  # the retrieved passage
    assert result.retrieved_chunk_count == 1
    assert result.prompt_version == PROMPT_VERSION
    assert result.model == "fake-llm"


def test_verified_answer_is_returned_with_source_metadata(
    db_session, candidate, settings, embeddings
) -> None:
    def responder(system, user):
        return {
            "status": "partially_answered",
            "answer": "FastAPI appears only in a personal project.",
            "evidence": [
                {"source_id": "D1", "quote": "phishing detection API with FastAPI"},
                {"source_id": "P1", "quote": "Name: Jordan Sample"},
            ],
        }

    result = _ask(
        db_session,
        candidate.id,
        "Professional FastAPI?",
        settings,
        embeddings,
        FakeLLMProvider(responder),
    )

    assert result.status == "partially_answered"
    assert result.rejected_evidence_count == 0
    document_evidence = next(e for e in result.evidence if e.source_id == "D1")
    assert document_evidence.source.document_title == "Resume"
    assert document_evidence.source.page_number == 1
    profile_evidence = next(e for e in result.evidence if e.source_id == "P1")
    assert profile_evidence.source.record_type == "candidate"
    assert profile_evidence.source.record_id == candidate.id


def test_fabricated_evidence_is_rejected_and_answer_withheld(
    db_session, candidate, settings, embeddings
) -> None:
    def responder(system, user):
        return {
            "status": "answered",
            "answer": "The candidate has 10 years of professional "
            "Kubernetes experience.",
            "evidence": [
                {"source_id": "D1", "quote": "10 years of Kubernetes"},
                {"source_id": "D7", "quote": "phishing detection API"},
            ],
        }

    result = _ask(
        db_session,
        candidate.id,
        "Kubernetes?",
        settings,
        embeddings,
        FakeLLMProvider(responder),
    )

    assert result.status == "unverified"
    assert result.answer == UNVERIFIED_MESSAGE
    assert result.evidence == []
    assert result.rejected_evidence_count == 2


def test_not_found_is_passed_through(
    db_session, candidate, settings, embeddings
) -> None:
    result = _ask(
        db_session, candidate.id, "Kubernetes?", settings, embeddings, FakeLLMProvider()
    )

    assert result.status == "not_found"
    assert "does not contain" in result.answer


def test_no_transaction_is_open_during_the_llm_call(
    db_session, candidate, settings, embeddings
) -> None:
    observed = {}

    def responder(system, user):
        observed["in_transaction"] = db_session.in_transaction()
        return {"status": "not_found", "answer": "Not in the profile.", "evidence": []}

    _ask(
        db_session,
        candidate.id,
        "Anything?",
        settings,
        embeddings,
        FakeLLMProvider(responder),
    )

    assert observed["in_transaction"] is False


def test_unknown_candidate(db_session, settings, embeddings) -> None:
    llm = FakeLLMProvider()

    with pytest.raises(CandidateNotFoundError):
        _ask(db_session, uuid.uuid4(), "Anything?", settings, embeddings, llm)
    assert llm.calls == []  # no LLM call wasted
