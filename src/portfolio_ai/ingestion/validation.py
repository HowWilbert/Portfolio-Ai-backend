"""Safety checks for uploaded files, run *before* any parser touches them.

Uploaded files are untrusted input (handoff section 7.4). The file name and
the Content-Type header are both chosen by the sender, so the file type is
determined from the file's own bytes (its "magic bytes" signature), and must
agree with the extension.
"""

import io
import zipfile
from pathlib import PurePath

from portfolio_ai.ingestion.exceptions import (
    DocumentLimitExceededError,
    DocumentParsingError,
    EmptyDocumentError,
    FileTooLargeError,
    UnsupportedFileTypeError,
)
from portfolio_ai.ingestion.types import FileType

PDF_SIGNATURE = b"%PDF-"
# The PDF spec allows a few junk bytes before the header; readers accept the
# signature anywhere in the first 1024 bytes.
PDF_SIGNATURE_SEARCH_WINDOW = 1024
ZIP_SIGNATURE = b"PK\x03\x04"
DOCX_MAIN_PART = "word/document.xml"

EXTENSION_TO_TYPE = {".pdf": FileType.PDF, ".docx": FileType.DOCX}

# A normal DOCX has a few dozen entries; thousands suggests a malicious archive.
MAX_DOCX_ENTRIES = 1000


def safe_file_name(file_name: str | None) -> str:
    """Strip any directory parts from a client-supplied file name.

    "../../etc/passwd" becomes "passwd". The name is only ever used as a
    label, never as a file-system path, but this keeps it harmless anyway.
    """
    name = PurePath((file_name or "").replace("\\", "/")).name.strip()
    return name[:255] or "document"


def check_file_size(size_bytes: int, max_bytes: int) -> None:
    if size_bytes == 0:
        raise EmptyDocumentError("The uploaded file is empty.")
    if size_bytes > max_bytes:
        raise FileTooLargeError(
            f"The file is {size_bytes / 1_048_576:.1f} MB; "
            f"the maximum is {max_bytes / 1_048_576:.0f} MB."
        )


def _sniff_file_type(content: bytes) -> FileType | None:
    """Identify the file from its bytes. Returns None if neither PDF nor DOCX."""
    if PDF_SIGNATURE in content[:PDF_SIGNATURE_SEARCH_WINDOW]:
        return FileType.PDF
    if content.startswith(ZIP_SIGNATURE):
        # Many formats are ZIP archives (.xlsx, .pptx, .jar ...). A Word
        # document is one that contains the main document part.
        try:
            with zipfile.ZipFile(io.BytesIO(content)) as archive:
                if DOCX_MAIN_PART in archive.namelist():
                    return FileType.DOCX
        except zipfile.BadZipFile:
            return None
    return None


def detect_file_type(content: bytes, file_name: str) -> FileType:
    """Return the file type, requiring the extension and the bytes to agree."""
    extension = PurePath(file_name).suffix.lower()

    if extension == ".doc":
        raise UnsupportedFileTypeError(
            "Legacy Word (.doc) files are not supported. "
            "Save the document as .docx and upload again."
        )
    claimed = EXTENSION_TO_TYPE.get(extension)
    if claimed is None:
        raise UnsupportedFileTypeError()

    actual = _sniff_file_type(content)
    if actual != claimed:
        raise UnsupportedFileTypeError(
            f"The file's contents do not match its {extension} extension."
        )
    return actual


def check_docx_archive(content: bytes, max_uncompressed_bytes: int) -> None:
    """Zip-bomb guard: inspect the archive's table of contents before unzipping.

    A tiny DOCX can declare members that expand to gigabytes. Python's zipfile
    refuses to decompress a member beyond its declared size (it fails with a
    CRC error instead), so the sum of declared sizes is a reliable upper bound
    on how much memory parsing can consume.
    """
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as archive:
            members = archive.infolist()
    except zipfile.BadZipFile as exc:
        raise DocumentParsingError() from exc

    if len(members) > MAX_DOCX_ENTRIES:
        raise DocumentLimitExceededError(
            f"The document contains too many internal parts "
            f"({len(members)}; maximum {MAX_DOCX_ENTRIES})."
        )

    total_uncompressed = sum(member.file_size for member in members)
    if total_uncompressed > max_uncompressed_bytes:
        raise DocumentLimitExceededError(
            f"The document expands to {total_uncompressed / 1_048_576:.0f} MB when "
            f"unpacked; the maximum is {max_uncompressed_bytes / 1_048_576:.0f} MB."
        )
