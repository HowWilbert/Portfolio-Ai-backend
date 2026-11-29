"""Grounded question answering: retrieve -> build prompt -> LLM -> VERIFY.

The candidate's knowledge base is the source of truth; the LLM only reads the
provided sources and writes the answer (handoff Milestone 8). Its output is
never trusted as-is:

1. Every evidence item must cite a source id that was actually provided.
2. Every quote must appear in that source's label or text (whitespace, case and
   Unicode differences ignored; "..." may join fragments that appear in order).
3. Evidence failing either check is removed and counted.
4. An answer that claims to answer the question but has no verified evidence
   left is replaced by a safe message and marked "unverified", so unsupported
   claims never reach a recruiter.

These checks are deterministic code, so fabricated citations are caught every
time, whatever the model does.
"""

import html
import logging
import re
import unicodedata
import uuid
from dataclasses import dataclass, field
from datetime import date
from typing import Literal

from sqlalchemy.orm import Session

from portfolio_ai.ai.embeddings import EmbeddingProvider
from portfolio_ai.ai.llm import LLMProvider
from portfolio_ai.ai.prompts.grounded_answer import (
    PROMPT_VERSION,
    SCHEMA_NAME,
    SYSTEM_PROMPT,
    AnswerDraft,
    ContextSource,
    build_user_message,
    document_sources,
    profile_sources,
)
from portfolio_ai.ai.retrieval import RetrievedChunk, retrieve_chunks
from portfolio_ai.core.config import Settings
from portfolio_ai.repositories.candidate_profile import get_candidate_profile
from portfolio_ai.services.document_ingestion import CandidateNotFoundError

logger = logging.getLogger(__name__)

AnswerStatus = Literal["answered", "partially_answered", "not_found", "unverified"]

UNVERIFIED_MESSAGE = (
    "I couldn't find verifiable support for an answer in the candidate's "
    "profile, so I can't answer this reliably."
)
MIN_QUOTE_FRAGMENT_CHARS = 3
_ELLIPSIS = re.compile(r"\s*(?:\.\.\.|…)\s*")
_WHITESPACE = re.compile(r"\s+")
_EDGE_PUNCTUATION = "\"'“”‘’`.,;: "


@dataclass(frozen=True, slots=True)
class VerifiedEvidence:
    source_id: str
    quote: str
    source: ContextSource


@dataclass(frozen=True, slots=True)
class AnswerResult:
    question: str
    status: AnswerStatus
    answer: str
    evidence: list[VerifiedEvidence]
    rejected_evidence_count: int
    retrieved_chunk_count: int
    model: str
    prompt_version: str
    input_tokens: int | None = None
    output_tokens: int | None = None
    # The passages given to the LLM. Internal only (evaluation and debugging):
    # neither the public chat nor the admin /ask response exposes them.
    retrieved_chunks: list[RetrievedChunk] = field(default_factory=list)


def _normalize(text: str) -> str:
    text = unicodedata.normalize("NFKC", html.unescape(text))
    return _WHITESPACE.sub(" ", text).strip().casefold()


def quote_in_source(quote: str, source_text: str) -> bool:
    """True if the quote appears in the source, allowing only formatting
    differences (whitespace, case, Unicode forms, surrounding quotation marks)
    and "..." between fragments that appear in order."""
    haystack = _normalize(source_text)
    fragments = [
        _normalize(fragment).strip(_EDGE_PUNCTUATION)
        for fragment in _ELLIPSIS.split(quote)
    ]
    fragments = [f for f in fragments if f]
    if not fragments or any(len(f) < MIN_QUOTE_FRAGMENT_CHARS for f in fragments):
        return False

    position = 0
    for fragment in fragments:
        found = haystack.find(fragment, position)
        if found == -1:
            return False
        position = found + len(fragment)
    return True


def verify_draft(
    draft: AnswerDraft, sources: list[ContextSource]
) -> tuple[AnswerStatus, str, list[VerifiedEvidence], int]:
    """Check the LLM's evidence against the sources it was given.

    Returns (status, answer, verified evidence, number of rejected items).
    """
    by_id = {source.source_id: source for source in sources}
    verified: list[VerifiedEvidence] = []
    seen: set[tuple[str, str]] = set()
    rejected = 0

    for item in draft.evidence:
        source_id = item.source_id.strip()
        source = by_id.get(source_id)
        if source is None:
            rejected += 1
            logger.warning("Rejected evidence: unknown source id %r", source_id)
            continue
        # The label is shown to the model as part of the source (and is
        # generated from the database), so quoting it is legitimate.
        if not quote_in_source(item.quote, f"{source.label}\n{source.text}"):
            rejected += 1
            logger.warning("Rejected evidence: quote not found in %s", source_id)
            # Quote text only at DEBUG: it may contain profile data.
            logger.debug("Rejected quote for %s: %r", source_id, item.quote[:200])
            continue
        key = (source_id, _normalize(item.quote))
        if key not in seen:
            seen.add(key)
            verified.append(VerifiedEvidence(source_id, item.quote, source))

    status: AnswerStatus = draft.status
    answer = draft.answer.strip()
    if status in ("answered", "partially_answered") and not verified:
        logger.warning(
            "Answer downgraded to 'unverified': status %s with no verified evidence "
            "(%d items rejected)",
            draft.status,
            rejected,
        )
        status, answer = "unverified", UNVERIFIED_MESSAGE

    return status, answer, verified, rejected


def answer_question(
    session: Session,
    *,
    candidate_id: uuid.UUID,
    question: str,
    settings: Settings,
    embedding_provider: EmbeddingProvider,
    llm_provider: LLMProvider,
    today: date | None = None,
) -> AnswerResult:
    """Answer a recruiter's question about a candidate, with verified evidence."""
    question = question.strip()
    candidate = get_candidate_profile(session, candidate_id)
    if candidate is None:
        raise CandidateNotFoundError()

    retrieval = retrieve_chunks(
        session,
        candidate_id=candidate_id,
        query=question,
        provider=embedding_provider,
        top_k=settings.retrieval_top_k,
        min_similarity=settings.retrieval_min_similarity,
    )
    sources = profile_sources(candidate, today or date.today()) + document_sources(
        retrieval.chunks
    )
    # Everything needed is now in plain objects: end the read transaction
    # before the slow LLM call, so no database connection or lock is held.
    session.commit()

    result = llm_provider.generate_structured(
        system=SYSTEM_PROMPT,
        user=build_user_message(question, sources),
        output_type=AnswerDraft,
        schema_name=SCHEMA_NAME,
    )
    status, answer, evidence, rejected = verify_draft(result.output, sources)

    logger.info(
        "Answered question for candidate %s: status=%s evidence=%d rejected=%d "
        "chunks=%d model=%s tokens=%s/%s",
        candidate_id,
        status,
        len(evidence),
        rejected,
        len(retrieval.chunks),
        result.model,
        result.input_tokens,
        result.output_tokens,
    )
    return AnswerResult(
        question=question,
        status=status,
        answer=answer,
        evidence=evidence,
        rejected_evidence_count=rejected,
        retrieved_chunk_count=len(retrieval.chunks),
        model=result.model,
        prompt_version=PROMPT_VERSION,
        input_tokens=result.input_tokens,
        output_tokens=result.output_tokens,
        retrieved_chunks=list(retrieval.chunks),
    )
