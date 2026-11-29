"""Request and response schemas for grounded question answering."""

import uuid
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from portfolio_ai.services.answering import AnswerResult


class AskRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    question: str = Field(min_length=1, max_length=1000)


class EvidenceRead(BaseModel):
    """One verified piece of evidence and where it comes from."""

    source_id: str = Field(description="Id used in the prompt, e.g. P3 or D1")
    quote: str = Field(description="Exact text from the source (verified)")
    kind: Literal["profile", "document"]
    label: str = Field(description="Human-readable source description")
    record_type: str | None = Field(
        description="Profile record type (profile evidence only)"
    )
    record_id: uuid.UUID | None
    document_id: uuid.UUID | None
    document_title: str | None
    page_number: int | None
    heading: str | None


class AskResponse(BaseModel):
    question: str
    status: Literal["answered", "partially_answered", "not_found", "unverified"] = (
        Field(
            description=(
                "answered / partially_answered: supported by verified evidence; "
                "not_found: the profile doesn't contain the information; "
                "unverified: the model's answer could not be supported and was "
                "withheld"
            )
        )
    )
    answer: str
    evidence: list[EvidenceRead]
    rejected_evidence_count: int = Field(
        description="Evidence items removed because they failed verification"
    )
    retrieved_chunk_count: int
    model: str
    prompt_version: str

    @classmethod
    def from_result(cls, result: AnswerResult) -> "AskResponse":
        return cls(
            question=result.question,
            status=result.status,
            answer=result.answer,
            evidence=[
                EvidenceRead(
                    source_id=item.source_id,
                    quote=item.quote,
                    kind=item.source.kind,
                    label=item.source.label,
                    record_type=item.source.record_type,
                    record_id=item.source.record_id,
                    document_id=item.source.document_id,
                    document_title=item.source.document_title,
                    page_number=item.source.page_number,
                    heading=item.source.heading,
                )
                for item in result.evidence
            ],
            rejected_evidence_count=result.rejected_evidence_count,
            retrieved_chunk_count=result.retrieved_chunk_count,
            model=result.model,
            prompt_version=result.prompt_version,
        )
