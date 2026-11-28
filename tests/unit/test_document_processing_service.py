"""Unit tests for chunk-and-embed orchestration."""

from collections.abc import Sequence

from portfolio_ai.ingestion.types import ExtractedDocument, FileType, TextSegment
from portfolio_ai.services.document_processing import (
    chunk_extracted_document,
    embed_chunks,
)


class SpyProvider:
    name, model, dimensions = "spy", "spy-model", 3

    def __init__(self) -> None:
        self.received: list[str] = []

    def embed_documents(self, texts: Sequence[str]) -> list[list[float]]:
        self.received.extend(texts)
        return [[float(i), 0.0, 0.0] for i in range(len(texts))]

    def embed_query(self, text: str) -> list[float]:
        raise AssertionError("not used")


def _document() -> ExtractedDocument:
    return ExtractedDocument(
        file_name="cv.pdf",
        file_type=FileType.PDF,
        size_bytes=1,
        page_count=2,
        segments=[
            TextSegment("Education", page_number=1),
            TextSegment("Projects", page_number=2),
        ],
        warnings=[],
    )


def test_chunking_uses_configured_sizes(make_settings) -> None:
    chunks = chunk_extracted_document(
        _document(), make_settings(chunk_max_tokens=100, chunk_overlap_tokens=10)
    )

    assert [c.text for c in chunks] == ["Education", "Projects"]


def test_embeds_chunks_with_context_headers_in_order(make_settings) -> None:
    document = _document()
    chunks = chunk_extracted_document(document, make_settings())
    provider = SpyProvider()

    embedded = embed_chunks(document, chunks, provider)

    assert provider.received == [
        "cv.pdf · page 1\n\nEducation",
        "cv.pdf · page 2\n\nProjects",
    ]
    assert [e.chunk.text for e in embedded] == ["Education", "Projects"]
    assert [e.vector[0] for e in embedded] == [0.0, 1.0]
    assert embedded[0].chunk.text == "Education"  # stored text has no header
