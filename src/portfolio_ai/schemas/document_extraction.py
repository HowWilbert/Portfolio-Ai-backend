"""Response schema for document text extraction (and optional chunk preview)."""

from pydantic import BaseModel, ConfigDict, Field

from portfolio_ai.ingestion.types import FileType

# How many leading vector values to show in a preview. Full vectors (e.g.
# 1,024 numbers per chunk) are meaningless to read and bloat the response.
EMBEDDING_PREVIEW_LENGTH = 8


class ChunkRead(BaseModel):
    index: int = Field(description="Position of the chunk in the document (0-based)")
    text: str
    token_count: int
    page_number: int | None
    heading: str | None
    embedding_preview: list[float] | None = Field(
        default=None,
        description=f"First {EMBEDDING_PREVIEW_LENGTH} vector values (embed=true only)",
    )


class EmbeddingInfo(BaseModel):
    provider: str
    model: str
    dimensions: int


class TextSegmentRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    page_number: int | None = Field(description="PDF page number (None for DOCX)")
    heading: str | None = Field(
        description="DOCX section heading, or a label such as 'Page header'"
    )
    text: str


class DocumentExtractionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    file_name: str
    file_type: FileType
    size_bytes: int
    page_count: int | None = Field(description="Number of pages (PDF only)")
    character_count: int
    segments: list[TextSegmentRead]
    warnings: list[str] = Field(
        description="Non-fatal issues, e.g. pages with no extractable text"
    )
    chunks: list[ChunkRead] | None = Field(
        default=None, description="Present when chunk=true or embed=true"
    )
    embedding: EmbeddingInfo | None = Field(
        default=None, description="Present when embed=true"
    )
