"""Document parsers, one per supported file type."""

from portfolio_ai.core.config import Settings
from portfolio_ai.ingestion.parsers.base import DocumentParser
from portfolio_ai.ingestion.parsers.docx_parser import DocxParser
from portfolio_ai.ingestion.parsers.pdf_parser import PdfParser
from portfolio_ai.ingestion.types import FileType


def get_parser(file_type: FileType, settings: Settings) -> DocumentParser:
    """Return the parser for a file type, configured with the current limits."""
    match file_type:
        case FileType.PDF:
            return PdfParser(max_pages=settings.max_pdf_pages)
        case FileType.DOCX:
            return DocxParser(
                max_uncompressed_bytes=settings.max_docx_uncompressed_bytes
            )


__all__ = ["DocumentParser", "DocxParser", "PdfParser", "get_parser"]
