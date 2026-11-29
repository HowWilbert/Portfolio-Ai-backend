"""Public chat route: POST /api/v1/chat (Milestone 9).

Unauthenticated and read-only (handoff §7.5), protected by rate limits.
The route only validates, rate-limits and maps to the public contract; the
answering pipeline lives in the services:

    router -> services/chat.py -> services/answering.py
           -> retrieval (pgvector) -> LLM -> verification
"""

from typing import Annotated

from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from portfolio_ai.ai.embeddings import get_embedding_provider
from portfolio_ai.ai.llm import get_llm_provider
from portfolio_ai.core.config import Settings, get_settings
from portfolio_ai.core.rate_limit import RateLimiter
from portfolio_ai.db.session import get_db_session
from portfolio_ai.schemas.chat import ChatRequest, ChatResponse
from portfolio_ai.schemas.errors import ErrorResponse
from portfolio_ai.services.chat import answer_public_question

router = APIRouter(tags=["chat"])


def _error(description: str) -> dict:
    return {"model": ErrorResponse, "description": description}


def _visitor_key(request: Request) -> str:
    """The client's IP address. Behind a proxy (e.g. Render), uvicorn must be
    started with --proxy-headers so this is the visitor's real IP from
    X-Forwarded-For rather than the proxy's (docs/09-deployment)."""
    return request.client.host if request.client else "unknown"


@router.post(
    "/chat",
    response_model=ChatResponse,
    summary="Ask a question about the candidate (public)",
    responses={
        422: _error("Invalid request"),
        429: _error("Too many requests (see Retry-After)"),
        502: _error("Embedding or LLM provider failed"),
        503: _error("Chat not configured, or the LLM is rate-limited"),
    },
)
def chat(
    body: ChatRequest,
    request: Request,
    session: Annotated[Session, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> ChatResponse:
    """Answer a recruiter's question using only the candidate's verified
    profile and documents, with sources for every claim."""
    limiter: RateLimiter = request.app.state.chat_rate_limiter
    # Checked after validation, so only well-formed questions use quota.
    limiter.check(_visitor_key(request))

    result = answer_public_question(
        session,
        message=body.message,
        settings=settings,
        embedding_provider=get_embedding_provider(settings),
        llm_provider=get_llm_provider(settings),
    )
    return ChatResponse.from_result(result)
