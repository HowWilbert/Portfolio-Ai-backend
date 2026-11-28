"""Response schema for document text extraction."""

from pydantic import BaseModel, ConfigDict, Field

from portfolio_ai.ingestion.types import FileType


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
