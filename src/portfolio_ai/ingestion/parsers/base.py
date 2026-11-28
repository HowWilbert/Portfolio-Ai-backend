"""The contract every document parser follows."""

from typing import Protocol

from portfolio_ai.ingestion.types import FileType, ParsedContent


class DocumentParser(Protocol):
    """Turns the bytes of one supported file type into raw text segments.

    A parser has exactly one responsibility: extraction. It does not validate
    the file type or size (done earlier by ingestion/validation.py), normalise
    text (ingestion/normalize.py), or know anything about HTTP or databases.
    That keeps parsers small, independently testable and easy to swap (see
    ADR-0004).

    Parsers raise errors from ingestion/exceptions.py for unreadable,
    encrypted or over-limit documents, never library-specific exceptions.
    """

    file_type: FileType

    def parse(self, content: bytes) -> ParsedContent: ...
