"""Unit tests for PDF text extraction."""

import threading
from collections.abc import Callable

import pytest

from portfolio_ai.ingestion.exceptions import (
    DocumentLimitExceededError,
    DocumentParsingError,
    EncryptedDocumentError,
)
from portfolio_ai.ingestion.parsers import PdfParser


@pytest.fixture
def parser() -> PdfParser:
    return PdfParser(max_pages=10)


def test_extracts_text_with_page_numbers(parser: PdfParser, make_pdf: Callable) -> None:
    result = parser.parse(make_pdf(["Education\nB.Tech", "Projects\nNetwork Security"]))

    assert result.page_count == 2
    assert [s.page_number for s in result.segments] == [1, 2]
    assert "B.Tech" in result.segments[0].text
    assert "Network Security" in result.segments[1].text
    assert result.warnings == []


def test_page_without_text_produces_warning(
    parser: PdfParser, make_pdf: Callable
) -> None:
    result = parser.parse(make_pdf(["Has text", "", "More text"]))

    assert [s.page_number for s in result.segments] == [1, 3]
    assert len(result.warnings) == 1
    assert "Page 2 has no extractable text" in result.warnings[0]


def test_page_limit_is_enforced(make_pdf: Callable) -> None:
    with pytest.raises(DocumentLimitExceededError, match="3 pages; the maximum is 2"):
        PdfParser(max_pages=2).parse(make_pdf(["a", "b", "c"]))


def test_encrypted_pdf_is_rejected(
    parser: PdfParser, make_encrypted_pdf: Callable
) -> None:
    with pytest.raises(EncryptedDocumentError):
        parser.parse(make_encrypted_pdf())


def test_corrupt_pdf_is_rejected(parser: PdfParser) -> None:
    with pytest.raises(DocumentParsingError):
        parser.parse(b"%PDF-1.4\nthis is not really a pdf")


def test_concurrent_parsing_is_safe(make_pdf: Callable) -> None:
    """PDFium isn't thread-safe; the parser's lock must serialise access so
    simultaneous uploads (FastAPI's thread pool) all succeed."""
    content = make_pdf([f"Page {i}" for i in range(5)])
    results, errors = [], []

    def work() -> None:
        try:
            results.append(PdfParser(max_pages=10).parse(content))
        except Exception as exc:  # noqa: BLE001 - collect any failure
            errors.append(exc)

    threads = [threading.Thread(target=work) for _ in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert errors == []
    assert all(len(r.segments) == 5 for r in results)
