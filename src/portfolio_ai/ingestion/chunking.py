"""Structure-aware chunking of extracted documents.

Why chunk: one vector for a whole document is a blurry average of everything
in it. Small, self-contained chunks let retrieval find the specific passage
that answers a question, and that passage becomes the evidence shown to users.

Strategy (handoff Milestone 5: "split by structure first, then enforce token
limits"):

1. Never cross a segment (PDF page / DOCX section), so each chunk's page or
   heading metadata is exact.
2. Within a segment, break text into *pieces* along natural boundaries,
   coarsest first, only going finer when a piece is still too long:
       paragraphs ("\\n\\n") -> lines ("\\n") -> sentences -> words -> tokens
3. Greedily pack pieces into chunks of at most ``max_tokens``.
4. Start each new chunk with the last few whole pieces of the previous one
   (up to ``overlap_tokens``), so an idea spanning a boundary isn't cut off.

The result is deterministic: the same document always gives the same chunks.
"""

import re
from dataclasses import dataclass

from portfolio_ai.ingestion.tokens import count_tokens, decode, encode
from portfolio_ai.ingestion.types import ExtractedDocument, TextSegment

_SENTENCE_BOUNDARY = re.compile(r"(?<=[.!?])\s+")


@dataclass(frozen=True, slots=True)
class Chunk:
    """One retrievable piece of a document, with where it came from."""

    index: int  # position within the document, starting at 0
    text: str
    token_count: int
    page_number: int | None = None
    heading: str | None = None


@dataclass(frozen=True, slots=True)
class _Piece:
    """A unit of text plus the separator that joins it to the previous piece."""

    text: str
    joiner: str


def _split(text: str, max_tokens: int) -> list[_Piece]:
    """Break ``text`` into pieces of at most ``max_tokens``, preferring the
    coarsest natural boundary that works."""
    pieces: list[_Piece] = []
    for paragraph in text.split("\n\n"):
        paragraph_pieces = _fit(paragraph, max_tokens, level=0)
        if not paragraph_pieces:
            continue
        # A paragraph is joined to the previous one by a blank line.
        first_joiner = "\n\n" if pieces else ""
        paragraph_pieces[0] = _Piece(paragraph_pieces[0].text, first_joiner)
        pieces.extend(paragraph_pieces)
    return pieces


# (separator to split on, joiner used to put the parts back together)
_LEVELS: list[tuple[re.Pattern[str] | str, str]] = [
    ("\n", "\n"),  # lines
    (_SENTENCE_BOUNDARY, " "),  # sentences
    (" ", " "),  # words
]


def _fit(text: str, max_tokens: int, level: int) -> list[_Piece]:
    """Return ``text`` as pieces that each fit in ``max_tokens``."""
    if not text.strip():
        return []
    if count_tokens(text) <= max_tokens:
        return [_Piece(text, "\n")]
    if level == len(_LEVELS):
        # A single "word" longer than the limit: cut by tokens.
        tokens = encode(text)
        return [
            _Piece(decode(tokens[start : start + max_tokens]), "")
            for start in range(0, len(tokens), max_tokens)
        ]

    separator, joiner = _LEVELS[level]
    parts = (
        separator.split(text)
        if isinstance(separator, re.Pattern)
        else text.split(separator)
    )
    pieces: list[_Piece] = []
    for position, part in enumerate(parts):
        sub_pieces = _fit(part, max_tokens, level + 1)
        if sub_pieces and position > 0:
            sub_pieces[0] = _Piece(sub_pieces[0].text, joiner)
        pieces.extend(sub_pieces)
    return pieces


def _join(pieces: list[_Piece]) -> str:
    if not pieces:
        return ""
    return pieces[0].text + "".join(p.joiner + p.text for p in pieces[1:])


def _overlap_tail(pieces: list[_Piece], overlap_tokens: int) -> list[_Piece]:
    """The longest run of whole pieces from the end within ``overlap_tokens``."""
    tail: list[_Piece] = []
    for piece in reversed(pieces):
        candidate = [piece, *tail]
        if count_tokens(_join(candidate)) > overlap_tokens:
            break
        tail = candidate
    return tail


def _chunk_segment(
    segment: TextSegment, max_tokens: int, overlap_tokens: int
) -> list[tuple[str, int]]:
    """Chunk one segment. Returns (text, token_count) pairs."""
    chunks: list[tuple[str, int]] = []
    current: list[_Piece] = []

    for piece in _split(segment.text, max_tokens):
        candidate = [*current, piece]
        if count_tokens(_join(candidate)) <= max_tokens:
            current = candidate
            continue

        # Close the current chunk, then start the next one with overlap.
        if current:
            text = _join(current)
            chunks.append((text, count_tokens(text)))
        current = [*_overlap_tail(current, overlap_tokens), piece]
        # If overlap + new piece is too big, drop overlap from the front.
        while len(current) > 1 and count_tokens(_join(current)) > max_tokens:
            current = current[1:]

    if current:
        text = _join(current)
        chunks.append((text, count_tokens(text)))
    return chunks


def chunk_document(
    document: ExtractedDocument, max_tokens: int, overlap_tokens: int
) -> list[Chunk]:
    """Split a document into chunks, keeping page/heading metadata."""
    if overlap_tokens >= max_tokens:
        raise ValueError("overlap_tokens must be less than max_tokens")

    chunks: list[Chunk] = []
    for segment in document.segments:
        for text, token_count in _chunk_segment(segment, max_tokens, overlap_tokens):
            chunks.append(
                Chunk(
                    index=len(chunks),
                    text=text.strip(),
                    token_count=token_count,
                    page_number=segment.page_number,
                    heading=segment.heading,
                )
            )
    return chunks


def embedding_text(chunk: Chunk, file_name: str) -> str:
    """The text actually sent to the embedding model for a chunk.

    A short context header ("resume.pdf · page 1" or "report.docx ·
    Architecture") tells the model where the passage comes from, which
    improves retrieval. Only the embedded text gets the header; the stored
    evidence text (``chunk.text``) stays clean.
    """
    location = (
        f"page {chunk.page_number}" if chunk.page_number is not None else chunk.heading
    )
    header = f"{file_name} · {location}" if location else file_name
    return f"{header}\n\n{chunk.text}"
