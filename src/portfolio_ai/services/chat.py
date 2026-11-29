"""Public chat service: answers recruiters' questions about the public candidate.

A thin layer over services/answering.py. It decides *which* candidate the
public chat is about (PUBLIC_CANDIDATE_ID, ADR-0010) and keeps internal
details (e.g. whether a configured id exists) out of public errors.
"""

import logging
import time

from sqlalchemy.orm import Session

from portfolio_ai.ai.embeddings import EmbeddingProvider
from portfolio_ai.ai.llm import LLMProvider
from portfolio_ai.core.config import Settings
from portfolio_ai.core.exceptions import AppError
from portfolio_ai.services.answering import AnswerResult, answer_question
from portfolio_ai.services.document_ingestion import CandidateNotFoundError

logger = logging.getLogger(__name__)


class ChatUnavailableError(AppError):
    status_code = 503
    code = "chat_unavailable"
    default_message = "The chat is not available right now."


def answer_public_question(
    session: Session,
    *,
    message: str,
    settings: Settings,
    embedding_provider: EmbeddingProvider,
    llm_provider: LLMProvider,
) -> AnswerResult:
    candidate_id = settings.public_candidate_id
    if candidate_id is None:
        raise ChatUnavailableError()

    started = time.perf_counter()
    try:
        result = answer_question(
            session,
            candidate_id=candidate_id,
            question=message,
            settings=settings,
            embedding_provider=embedding_provider,
            llm_provider=llm_provider,
        )
    except CandidateNotFoundError as exc:
        # A misconfiguration, not the visitor's fault: don't reveal ids.
        logger.error("PUBLIC_CANDIDATE_ID %s does not exist", candidate_id)
        raise ChatUnavailableError() from exc

    # Facts about the request only; the question text is never logged.
    logger.info(
        "Public chat answered: status=%s sources=%d latency_ms=%d",
        result.status,
        len(result.evidence),
        (time.perf_counter() - started) * 1000,
    )
    return result
