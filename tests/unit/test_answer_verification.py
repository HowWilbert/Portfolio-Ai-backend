"""Unit tests for citation verification: the safety layer that keeps
fabricated or unsupported evidence away from recruiters."""

import pytest

from portfolio_ai.ai.prompts.grounded_answer import AnswerDraft, ContextSource
from portfolio_ai.services.answering import (
    UNVERIFIED_MESSAGE,
    quote_in_source,
    verify_draft,
)

SOURCE_TEXT = (
    "Title: Network Security\nContext: Personal project\n"
    "Description: Phishing detection system serving predictions via FastAPI "
    "with MongoDB Atlas.\nSkills used: Python, FastAPI & MLflow"
)

SOURCES = [
    ContextSource(
        source_id="P5",
        kind="profile",
        label="Project (Personal project): Network Security",
        text=SOURCE_TEXT,
    ),
    ContextSource(
        source_id="D1",
        kind="document",
        label="Resume, page 1",
        text="Data Specialist Intern at Docstribe AI",
    ),
]


@pytest.mark.parametrize(
    "quote",
    [
        "serving predictions via FastAPI",
        "SERVING   predictions\nvia fastapi",  # case and whitespace
        '"Skills used: Python, FastAPI"',  # surrounding quotation marks
        "Phishing detection system ... with MongoDB Atlas",  # ellipsis, in order
        "Phishing detection system … MongoDB Atlas.",  # unicode ellipsis
        "FastAPI &amp; MLflow",  # HTML-escaped as the model saw it
    ],
)
def test_genuine_quotes_are_accepted(quote: str) -> None:
    assert quote_in_source(quote, SOURCE_TEXT)


@pytest.mark.parametrize(
    "quote",
    [
        "used FastAPI professionally for three years",  # fabricated
        "MongoDB Atlas ... Phishing detection system",  # fragments out of order
        "serving predictions via Flask",  # altered
        "a",  # too short to mean anything
        "...",  # nothing at all
        "",
    ],
)
def test_fabricated_or_trivial_quotes_are_rejected(quote: str) -> None:
    assert not quote_in_source(quote, SOURCE_TEXT)


def _draft(
    status="answered", answer="FastAPI appears in a personal project.", evidence=()
):
    return AnswerDraft(
        status=status,
        answer=answer,
        evidence=[{"source_id": s, "quote": q} for s, q in evidence],
    )


def test_verified_evidence_is_kept_with_its_source() -> None:
    status, answer, evidence, rejected = verify_draft(
        _draft(evidence=[("P5", "serving predictions via FastAPI")]), SOURCES
    )

    assert (status, rejected) == ("answered", 0)
    assert evidence[0].source.label == "Project (Personal project): Network Security"


def test_quote_from_the_source_label_is_accepted() -> None:
    _, _, evidence, rejected = verify_draft(
        _draft(evidence=[("P5", "Project (Personal project): Network Security")]),
        SOURCES,
    )

    assert (len(evidence), rejected) == (1, 0)


def test_unknown_source_id_is_rejected() -> None:
    status, _, evidence, rejected = verify_draft(
        _draft(
            evidence=[
                ("P99", "serving predictions via FastAPI"),
                ("P5", "serving predictions via FastAPI"),
            ]
        ),
        SOURCES,
    )

    assert (status, len(evidence), rejected) == ("answered", 1, 1)


def test_quote_attributed_to_the_wrong_source_is_rejected() -> None:
    _, _, evidence, rejected = verify_draft(
        _draft(
            evidence=[
                ("D1", "serving predictions via FastAPI"),
                ("P5", "Context: Personal project"),
            ]
        ),
        SOURCES,
    )

    assert (len(evidence), rejected) == (1, 1)


def test_answer_without_any_verified_evidence_is_withheld() -> None:
    status, answer, evidence, rejected = verify_draft(
        _draft(
            answer="The candidate has 10 years of Kubernetes experience.",
            evidence=[("P5", "10 years of Kubernetes experience")],
        ),
        SOURCES,
    )

    assert status == "unverified"
    assert answer == UNVERIFIED_MESSAGE
    assert "Kubernetes" not in answer
    assert (evidence, rejected) == ([], 1)


def test_partial_answer_without_evidence_is_also_withheld() -> None:
    status, _, _, _ = verify_draft(_draft(status="partially_answered"), SOURCES)

    assert status == "unverified"


def test_not_found_needs_no_evidence() -> None:
    status, answer, evidence, rejected = verify_draft(
        _draft(
            status="not_found",
            answer="The candidate's profile does not mention Kubernetes.",
        ),
        SOURCES,
    )

    assert status == "not_found"
    assert answer == "The candidate's profile does not mention Kubernetes."
    assert (evidence, rejected) == ([], 0)


def test_duplicate_evidence_is_collapsed() -> None:
    _, _, evidence, _ = verify_draft(
        _draft(evidence=[("P5", "via FastAPI"), ("P5", "VIA  FastAPI")]), SOURCES
    )

    assert len(evidence) == 1
