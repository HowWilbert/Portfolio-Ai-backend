"""Document extraction service: the single entry point for turning an
uploaded file into clean, located text.

Pipeline:
    sanitise name -> check size -> detect type (magic bytes) -> parse
    -> normalise -> drop empty segments -> fail if nothing is left

The service knows nothing about HTTP, so the same code serves the API route,
tests, and (Milestone 6) the ingestion pipeline that stores documents.
"""

import logging

from portfolio_ai.core.config import Settings
from portfolio_ai.ingestion.exceptions import EmptyDocumentError
from portfolio_ai.ingestion.normalize import normalize_text
from portfolio_ai.ingestion.parsers import get_parser
from portfolio_ai.ingestion.types import ExtractedDocument, TextSegment
from portfolio_ai.ingestion.validation import (
    check_file_size,
    detect_file_type,
    safe_file_name,
)

logger = logging.getLogger(__name__)


def extract_document(
    content: bytes, file_name: str | None, settings: Settings
) -> ExtractedDocument:
    """Validate and extract text from an uploaded PDF or DOCX.

    Raises an ``ingestion.exceptions.DocumentError`` subclass for any file
    that is unsupported, too large, encrypted, corrupt, over a limit or empty.
    """
    name = safe_file_name(file_name)
    check_file_size(len(content), settings.max_upload_size_bytes)
    file_type = detect_file_type(content, name)

    parsed = get_parser(file_type, settings).parse(content)

    segments = []
    for segment in parsed.segments:
        text = normalize_text(segment.text)
        if text:
            segments.append(
                TextSegment(
                    text=text,
                    page_number=segment.page_number,
                    heading=normalize_text(segment.heading)
                    if segment.heading
                    else None,
                )
            )

    if not segments:
        raise EmptyDocumentError()

    document = ExtractedDocument(
        file_name=name,
        file_type=file_type,
        size_bytes=len(content),
        page_count=parsed.page_count,
        segments=segments,
        warnings=list(parsed.warnings),
    )
    # Log facts about the file, never its contents (it may hold personal data).
    logger.info(
        "Extracted %s: type=%s size=%d pages=%s segments=%d chars=%d warnings=%d",
        document.file_name,
        document.file_type,
        document.size_bytes,
        document.page_count,
        len(document.segments),
        document.character_count,
        len(document.warnings),
    )
    return document
