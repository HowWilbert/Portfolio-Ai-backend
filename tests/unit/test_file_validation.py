"""Unit tests for upload safety checks: file type, size and zip bombs."""

import io
import zipfile
from collections.abc import Callable

import pytest

from portfolio_ai.ingestion.exceptions import (
    DocumentLimitExceededError,
    DocumentParsingError,
    EmptyDocumentError,
    FileTooLargeError,
    UnsupportedFileTypeError,
)
from portfolio_ai.ingestion.types import FileType
from portfolio_ai.ingestion.validation import (
    MAX_DOCX_ENTRIES,
    check_docx_archive,
    check_file_size,
    detect_file_type,
    safe_file_name,
)


def _zip(entries: dict[str, bytes]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, data in entries.items():
            archive.writestr(name, data)
    return buffer.getvalue()


# ---------- file type detection ----------
def test_detects_pdf(make_pdf: Callable) -> None:
    assert detect_file_type(make_pdf(["Hello"]), "cv.pdf") is FileType.PDF


def test_detects_docx(make_docx: Callable) -> None:
    content = make_docx(lambda d: d.add_paragraph("Hello"))

    assert detect_file_type(content, "cv.docx") is FileType.DOCX


def test_extension_is_case_insensitive(make_pdf: Callable) -> None:
    assert detect_file_type(make_pdf(["Hello"]), "CV.PDF") is FileType.PDF


def test_renamed_executable_is_rejected() -> None:
    fake = b"MZ\x90\x00 this is really a Windows executable"

    with pytest.raises(UnsupportedFileTypeError, match="do not match"):
        detect_file_type(fake, "resume.pdf")


def test_docx_renamed_to_pdf_is_rejected(make_docx: Callable) -> None:
    content = make_docx(lambda d: d.add_paragraph("Hello"))

    with pytest.raises(UnsupportedFileTypeError, match="do not match"):
        detect_file_type(content, "resume.pdf")


def test_pdf_renamed_to_docx_is_rejected(make_pdf: Callable) -> None:
    with pytest.raises(UnsupportedFileTypeError, match="do not match"):
        detect_file_type(make_pdf(["Hello"]), "resume.docx")


def test_other_zip_formats_are_not_docx() -> None:
    """An .xlsx (or any ZIP) is not a Word document, even if renamed .docx."""
    spreadsheet = _zip({"xl/workbook.xml": b"<workbook/>"})

    with pytest.raises(UnsupportedFileTypeError):
        detect_file_type(spreadsheet, "data.docx")


@pytest.mark.parametrize("name", ["notes.txt", "photo.png", "no_extension", ""])
def test_unsupported_extensions_are_rejected(name: str, make_pdf: Callable) -> None:
    with pytest.raises(UnsupportedFileTypeError, match="Only PDF"):
        detect_file_type(make_pdf(["Hello"]), name)


def test_legacy_doc_gets_a_helpful_message() -> None:
    with pytest.raises(UnsupportedFileTypeError, match="Save the document as .docx"):
        detect_file_type(b"\xd0\xcf\x11\xe0 legacy word", "old.doc")


# ---------- size ----------
def test_empty_file_is_rejected() -> None:
    with pytest.raises(EmptyDocumentError):
        check_file_size(0, max_bytes=100)


def test_file_over_limit_is_rejected() -> None:
    with pytest.raises(FileTooLargeError):
        check_file_size(101, max_bytes=100)


def test_file_at_limit_is_accepted() -> None:
    check_file_size(100, max_bytes=100)


# ---------- zip-bomb guard ----------
def test_docx_expanding_beyond_limit_is_rejected() -> None:
    # 2 MB of zeros compresses to a few KB, the essence of a zip bomb.
    bomb = _zip({"word/document.xml": b"\0" * (2 * 1024 * 1024)})
    assert len(bomb) < 50_000

    with pytest.raises(DocumentLimitExceededError, match="expands to"):
        check_docx_archive(bomb, max_uncompressed_bytes=1024 * 1024)


def test_docx_with_too_many_entries_is_rejected() -> None:
    archive = _zip({f"part{i}.xml": b"x" for i in range(MAX_DOCX_ENTRIES + 1)})

    with pytest.raises(DocumentLimitExceededError, match="too many internal parts"):
        check_docx_archive(archive, max_uncompressed_bytes=50 * 1024 * 1024)


def test_corrupt_archive_is_rejected() -> None:
    with pytest.raises(DocumentParsingError):
        check_docx_archive(b"PK\x03\x04 truncated garbage", max_uncompressed_bytes=1024)


# ---------- file names ----------
@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("resume.pdf", "resume.pdf"),
        ("../../etc/passwd", "passwd"),
        ("C:\\Users\\me\\cv.docx", "cv.docx"),
        ("", "document"),
        (None, "document"),
        ("a" * 300 + ".pdf", "a" * 255),
    ],
)
def test_safe_file_name(raw: str | None, expected: str) -> None:
    assert safe_file_name(raw) == expected
