"""Request and response schemas for semantic search (admin API)."""

import uuid

from pydantic import BaseModel, ConfigDict, Field

from portfolio_ai.ai.retrieval import MAX_TOP_K
from portfolio_ai.models.enums import DocumentType


class SearchRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    query: str = Field(min_length=1, max_length=1000, description="A question")
    top_k: int | None = Field(
        default=None, ge=1, le=MAX_TOP_K, description="Default: RETRIEVAL_TOP_K"
    )
    min_similarity: float | None = Field(
        default=None, ge=0.0, le=1.0, description="Default: RETRIEVAL_MIN_SIMILARITY"
    )
    document_types: list[DocumentType] | None = Field(
        default=None, description="Only search these document types"
    )


class RetrievedChunkRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    chunk_id: uuid.UUID
    chunk_index: int
    text: str
    similarity: float = Field(
        description="1 - cosine distance; higher is more relevant"
    )
    page_number: int | None
    heading: str | None
    document_id: uuid.UUID
    document_title: str
    document_type: DocumentType
    file_name: str


class SearchResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    query: str
    top_k: int
    min_similarity: float
    embedding_model: str
    chunks: list[RetrievedChunkRead] = Field(
        description="Best first; empty means nothing relevant was found"
    )
