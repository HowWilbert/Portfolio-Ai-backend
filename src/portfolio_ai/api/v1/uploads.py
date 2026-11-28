"""Shared helper for routes that accept file uploads."""

from fastapi import UploadFile

from portfolio_ai.core.config import Settings
from portfolio_ai.ingestion.exceptions import FileTooLargeError


def read_upload(file: UploadFile, settings: Settings) -> bytes:
    """Read an uploaded file, refusing anything over the size limit.

    Reads at most one byte past the limit: enough to know the file is too
    large without loading an arbitrarily large file into memory. (The
    body-size middleware has already rejected grossly oversized requests.)
    """
    content = file.file.read(settings.max_upload_size_bytes + 1)
    if len(content) > settings.max_upload_size_bytes:
        raise FileTooLargeError(
            f"The file exceeds the maximum upload size of "
            f"{settings.max_upload_size_mb} MB."
        )
    return content
