"""Prepare extracted documents for semantic retrieval: chunk, then embed.

Milestone 5 stops here (nothing is stored). Milestone 6 adds persisting the
document, its chunks and their vectors in PostgreSQL/pgvector.
"""

from dataclasses import dataclass

from portfolio_ai.ai.embeddings import EmbeddingProvider
from portfolio_ai.core.config import Settings
from portfolio_ai.ingestion.chunking import Chunk, chunk_document, embedding_text
from portfolio_ai.ingestion.types import ExtractedDocument


@dataclass(frozen=True, slots=True)
class EmbeddedChunk:
    chunk: Chunk
    vector: list[float]


def chunk_extracted_document(
    document: ExtractedDocument, settings: Settings
) -> list[Chunk]:
    """Split a document using the configured chunk size and overlap."""
    return chunk_document(
        document,
        max_tokens=settings.chunk_max_tokens,
        overlap_tokens=settings.chunk_overlap_tokens,
    )


def embed_chunks(
    document: ExtractedDocument, chunks: list[Chunk], provider: EmbeddingProvider
) -> list[EmbeddedChunk]:
    """Embed chunks (with their context headers) in as few API calls as the
    provider's batching allows. Vectors are matched to chunks by position;
    providers validate that one vector comes back per text."""
    texts = [embedding_text(chunk, document.file_name) for chunk in chunks]
    vectors = provider.embed_documents(texts)
    return [
        EmbeddedChunk(chunk=chunk, vector=vector)
        for chunk, vector in zip(chunks, vectors, strict=True)
    ]
