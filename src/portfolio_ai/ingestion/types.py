"""Data types produced by document extraction.

These are plain dataclasses (not Pydantic models or database models): they
are the internal result of extraction, passed from parsers to the service and,
in Milestone 5, on to chunking. The API converts them to response schemas.
"""

from dataclasses import dataclass, field
from enum import StrEnum


class FileType(StrEnum):
    PDF = "pdf"
    DOCX = "docx"


@dataclass(frozen=True, slots=True)
class TextSegment:
    """A piece of extracted text plus where it came from.

    - PDF: one segment per page (``page_number`` set).
    - DOCX: one segment per heading section (``heading`` set when the section
      starts with a Heading/Title style), plus header/footer/text-box segments.
      DOCX files have no fixed pages, so ``page_number`` is None.

    This location metadata is what later lets an answer cite its source,
    e.g. "AI_engineer.pdf, page 1" or "report.docx, section 'Architecture'".
    """

    text: str
    page_number: int | None = None
    heading: str | None = None


@dataclass(frozen=True, slots=True)
class ParsedContent:
    """What a parser returns: raw (not yet normalised) text segments."""

    segments: list[TextSegment]
    page_count: int | None = None
    warnings: list[str] = field(default_factory=list)


@dataclass(frozen=True, slots=True)
class ExtractedDocument:
    """The final, normalised result of extracting one document."""

    file_name: str
    file_type: FileType
    size_bytes: int
    page_count: int | None
    segments: list[TextSegment]
    warnings: list[str]

    @property
    def text(self) -> str:
        """All segments joined into one string, separated by blank lines."""
        return "\n\n".join(segment.text for segment in self.segments)

    @property
    def character_count(self) -> int:
        return sum(len(segment.text) for segment in self.segments)
