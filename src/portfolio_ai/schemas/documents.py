"""Response schemas for stored documents and candidates (admin API)."""

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from portfolio_ai.ingestion.types import FileType
from portfolio_ai.models.enums import DocumentType


class CandidateSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    full_name: str


class DocumentRead(BaseModel):
    """A stored document's metadata (no chunk text, no vectors)."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    candidate_id: uuid.UUID
    title: str
    file_name: str
    file_type: FileType
    document_type: DocumentType
    size_bytes: int
    page_count: int | None
    character_count: int
    chunk_count: int
    sha256: str = Field(description="SHA-256 of the file's bytes")
    embedding_model: str
    embedding_dimensions: int
    created_at: datetime
    updated_at: datetime


class DocumentChunkRead(BaseModel):
    """A stored chunk: the evidence text and where it came from.

    Vectors are deliberately not returned: they are only useful to the
    similarity search, not to people.
    """

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    chunk_index: int
    text: str
    token_count: int
    page_number: int | None
    heading: str | None


class DocumentDetail(DocumentRead):
    chunks: list[DocumentChunkRead]
