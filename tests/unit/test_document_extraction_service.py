"""Unit tests for the document extraction service (the full pipeline)."""

from collections.abc import Callable

import pytest

from portfolio_ai.ingestion.exceptions import (
    EmptyDocumentError,
    FileTooLargeError,
    UnsupportedFileTypeError,
)
from portfolio_ai.ingestion.types import FileType
from portfolio_ai.services.document_extraction import extract_document


def test_pdf_end_to_end(make_settings: Callable, make_pdf: Callable) -> None:
    content = make_pdf(["Skills:   Python,    SQL", ""])

    document = extract_document(content, "../cv.pdf", make_settings())

    assert document.file_name == "cv.pdf"  # directory parts stripped
    assert document.file_type is FileType.PDF
    assert document.size_bytes == len(content)
    assert document.page_count == 2
    assert document.segments[0].text == "Skills: Python, SQL"  # normalised
    assert document.character_count == len("Skills: Python, SQL")
    assert len(document.warnings) == 1  # page 2 is blank


def test_docx_end_to_end(make_settings: Callable, make_docx: Callable) -> None:
    def build(d) -> None:
        d.add_heading("Summary", level=1)
        d.add_paragraph("•  Builds\u00a0ML systems")

    document = extract_document(make_docx(build), "cv.docx", make_settings())

    assert document.file_type is FileType.DOCX
    assert document.segments[0].heading == "Summary"
    assert document.segments[0].text == "- Builds ML systems"


def test_document_with_no_text_anywhere_is_rejected(
    make_settings: Callable, make_pdf: Callable
) -> None:
    with pytest.raises(EmptyDocumentError):
        extract_document(make_pdf(["", ""]), "scan.pdf", make_settings())


def test_empty_upload_is_rejected(make_settings: Callable) -> None:
    with pytest.raises(EmptyDocumentError):
        extract_document(b"", "cv.pdf", make_settings())


def test_size_limit_comes_from_settings(
    make_settings: Callable, make_pdf: Callable
) -> None:
    content = make_pdf(["x" * 100])
    settings = make_settings(max_upload_size_mb=1)

    extract_document(content, "cv.pdf", settings)  # small file: fine
    with pytest.raises(FileTooLargeError):
        extract_document(content + b"\0" * (1024 * 1024), "cv.pdf", settings)


def test_type_is_checked_before_parsing(make_settings: Callable) -> None:
    with pytest.raises(UnsupportedFileTypeError):
        extract_document(b"plain text", "cv.pdf", make_settings())
