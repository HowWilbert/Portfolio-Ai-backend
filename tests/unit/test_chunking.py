"""Unit tests for structure-aware chunking."""

import pytest

from portfolio_ai.ingestion.chunking import Chunk, chunk_document, embedding_text
from portfolio_ai.ingestion.tokens import count_tokens
from portfolio_ai.ingestion.types import ExtractedDocument, FileType, TextSegment


def _document(*segments: TextSegment) -> ExtractedDocument:
    return ExtractedDocument(
        file_name="cv.pdf",
        file_type=FileType.PDF,
        size_bytes=1,
        page_count=len(segments),
        segments=list(segments),
        warnings=[],
    )


def _long_text(lines: int) -> str:
    return "\n".join(
        f"Line {i}: designed and maintained data pipelines for project number {i}."
        for i in range(lines)
    )


def test_short_segments_become_one_chunk_each_with_metadata() -> None:
    document = _document(
        TextSegment("Page one text.", page_number=1),
        TextSegment("Section text.", heading="Experience"),
    )

    chunks = chunk_document(document, max_tokens=400, overlap_tokens=60)

    assert chunks == [
        Chunk(index=0, text="Page one text.", token_count=4, page_number=1),
        Chunk(index=1, text="Section text.", token_count=3, heading="Experience"),
    ]


def test_chunks_never_cross_segments() -> None:
    document = _document(
        TextSegment("Alpha.", page_number=1), TextSegment("Beta.", page_number=2)
    )

    chunks = chunk_document(document, max_tokens=400, overlap_tokens=60)

    assert [(c.text, c.page_number) for c in chunks] == [("Alpha.", 1), ("Beta.", 2)]


def test_long_text_respects_max_tokens_and_overlaps() -> None:
    document = _document(TextSegment(_long_text(60), page_number=1))

    chunks = chunk_document(document, max_tokens=120, overlap_tokens=30)

    assert len(chunks) > 3
    assert all(c.token_count <= 120 for c in chunks)
    assert all(c.token_count == count_tokens(c.text) for c in chunks)
    assert [c.index for c in chunks] == list(range(len(chunks)))
    for previous, current in zip(chunks, chunks[1:], strict=False):
        previous_lines = previous.text.splitlines()
        shared = [line for line in current.text.splitlines() if line in previous_lines]
        assert shared, "consecutive chunks should share overlapping lines"
        assert count_tokens("\n".join(shared)) <= 30


def test_zero_overlap_means_no_shared_lines() -> None:
    document = _document(TextSegment(_long_text(40), page_number=1))

    chunks = chunk_document(document, max_tokens=120, overlap_tokens=0)

    all_lines = [line for c in chunks for line in c.text.splitlines()]
    assert len(all_lines) == len(set(all_lines)) == 40


def test_no_text_is_lost() -> None:
    text = _long_text(50)
    chunks = chunk_document(
        _document(TextSegment(text, page_number=1)), max_tokens=100, overlap_tokens=20
    )

    covered = {line for c in chunks for line in c.text.splitlines()}
    assert covered == set(text.splitlines())


def test_paragraph_breaks_are_kept_inside_chunks() -> None:
    document = _document(TextSegment("First paragraph.\n\nSecond paragraph."))

    assert chunk_document(document, 400, 60)[0].text == (
        "First paragraph.\n\nSecond paragraph."
    )


def test_long_line_is_split_at_sentences() -> None:
    sentences = [f"Sentence number {i} describes one achievement." for i in range(40)]
    document = _document(TextSegment(" ".join(sentences)))

    chunks = chunk_document(document, max_tokens=60, overlap_tokens=10)

    assert all(c.token_count <= 60 for c in chunks)
    # Every chunk starts at a sentence boundary, never mid-sentence.
    assert all(c.text.startswith("Sentence number") for c in chunks)


def test_text_without_any_boundaries_is_still_split() -> None:
    """A single enormous 'word' (no spaces) falls back to cutting by tokens."""
    document = _document(TextSegment("x" * 5000))

    chunks = chunk_document(document, max_tokens=100, overlap_tokens=0)

    assert all(c.token_count <= 100 for c in chunks)
    assert "".join(c.text for c in chunks) == "x" * 5000


def test_chunking_is_deterministic() -> None:
    document = _document(TextSegment(_long_text(30), page_number=1))

    assert chunk_document(document, 100, 20) == chunk_document(document, 100, 20)


def test_overlap_must_be_smaller_than_max() -> None:
    with pytest.raises(ValueError, match="overlap"):
        chunk_document(_document(TextSegment("x")), max_tokens=100, overlap_tokens=100)


@pytest.mark.parametrize(
    ("chunk", "expected_header"),
    [
        (Chunk(0, "Body", 1, page_number=3), "cv.pdf · page 3"),
        (Chunk(0, "Body", 1, heading="Projects"), "cv.pdf · Projects"),
        (Chunk(0, "Body", 1), "cv.pdf"),
    ],
)
def test_embedding_text_adds_context_header(chunk: Chunk, expected_header: str) -> None:
    assert embedding_text(chunk, "cv.pdf") == f"{expected_header}\n\nBody"
