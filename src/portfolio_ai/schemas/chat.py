"""Public chat contract (POST /api/v1/chat). See docs/06-api/API_SPECIFICATION.md.

Deliberately leaner than the admin /ask response: recruiters get the answer,
its status and verifiable sources, but no database ids, model name, prompt
version or verification internals.
"""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from portfolio_ai.services.answering import AnswerResult, VerifiedEvidence


class ChatRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    message: str = Field(min_length=1, max_length=1000, description="The question")


class ChatSource(BaseModel):
    type: Literal["profile", "document"]
    title: str = Field(description="Profile fact label or document title")
    location: str | None = Field(
        description="Document page ('page 1') or section heading; null for profile"
    )
    quote: str = Field(description="Exact text from the source (verified)")

    @classmethod
    def from_evidence(cls, item: VerifiedEvidence) -> "ChatSource":
        source = item.source
        if source.kind == "document":
            location = (
                f"page {source.page_number}"
                if source.page_number is not None
                else source.heading
            )
            title = source.document_title or source.label
        else:
            location, title = None, source.label
        return cls(type=source.kind, title=title, location=location, quote=item.quote)


class ChatResponse(BaseModel):
    answer: str
    status: Literal["answered", "partially_answered", "not_found", "unverified"]
    sources: list[ChatSource]

    @classmethod
    def from_result(cls, result: AnswerResult) -> "ChatResponse":
        return cls(
            answer=result.answer,
            status=result.status,
            sources=[ChatSource.from_evidence(item) for item in result.evidence],
        )
