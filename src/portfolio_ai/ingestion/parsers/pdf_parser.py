"""PDF text extraction using pypdfium2 (Google's PDFium engine). See ADR-0004."""

import threading

import pypdfium2 as pdfium

from portfolio_ai.ingestion.exceptions import (
    DocumentLimitExceededError,
    DocumentParsingError,
    EncryptedDocumentError,
)
from portfolio_ai.ingestion.types import FileType, ParsedContent, TextSegment

# PDFium is not thread-safe: no two threads may call into it at the same time,
# even for different documents (pypdfium2 docs, "Incompatibility with
# Threading"). FastAPI runs synchronous endpoints in a thread pool, so
# concurrent uploads would otherwise call PDFium in parallel and could crash
# the process. All PDFium work happens while holding this lock.
_PDFIUM_LOCK = threading.Lock()


class PdfParser:
    """Extracts text page by page, keeping page numbers for citations."""

    file_type = FileType.PDF

    def __init__(self, max_pages: int) -> None:
        self.max_pages = max_pages

    def parse(self, content: bytes) -> ParsedContent:
        with _PDFIUM_LOCK:
            pdf = self._open(content)
            try:
                page_count = len(pdf)
                if page_count > self.max_pages:
                    raise DocumentLimitExceededError(
                        f"The PDF has {page_count} pages; "
                        f"the maximum is {self.max_pages}."
                    )

                segments: list[TextSegment] = []
                warnings: list[str] = []
                for index in range(page_count):
                    page_number = index + 1
                    text = self._page_text(pdf, index)
                    if not text.strip():
                        warnings.append(
                            f"Page {page_number} has no extractable text "
                            "(it may be a scanned image; OCR is not supported)."
                        )
                        continue
                    segments.append(TextSegment(text=text, page_number=page_number))
            finally:
                pdf.close()

        return ParsedContent(
            segments=segments, page_count=page_count, warnings=warnings
        )

    @staticmethod
    def _open(content: bytes) -> pdfium.PdfDocument:
        try:
            return pdfium.PdfDocument(content)
        except pdfium.PdfiumError as exc:
            # PDFium reports a missing/incorrect password as a distinct error.
            if "password" in str(exc).lower():
                raise EncryptedDocumentError() from exc
            raise DocumentParsingError() from exc

    @staticmethod
    def _page_text(pdf: pdfium.PdfDocument, index: int) -> str:
        page = pdf[index]
        try:
            text_page = page.get_textpage()
            try:
                return text_page.get_text_bounded()
            finally:
                text_page.close()
        finally:
            page.close()
