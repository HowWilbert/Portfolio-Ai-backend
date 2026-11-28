"""The contract every embedding provider follows, plus shared validation.

An embedding provider turns text into vectors: fixed-length lists of numbers
where texts with similar meaning end up close together (small cosine
distance). The rest of the application only depends on this interface, so the
provider can be swapped by configuration (handoff Milestone 5; ADR-0006).
"""

import math
from collections.abc import Sequence
from typing import Protocol

from portfolio_ai.ai.embeddings.exceptions import EmbeddingProviderError


class EmbeddingProvider(Protocol):
    name: str  # e.g. "voyage"
    model: str  # e.g. "voyage-4"
    dimensions: int  # length of every vector, e.g. 1024

    def embed_documents(self, texts: Sequence[str]) -> list[list[float]]:
        """Embed passages to be stored and searched (e.g. document chunks)."""
        ...

    def embed_query(self, text: str) -> list[float]:
        """Embed a search query (e.g. a recruiter's question).

        Queries and documents are embedded slightly differently by good
        models ("asymmetric" retrieval), which improves matching.
        """
        ...

    def embed_queries(self, texts: Sequence[str]) -> list[list[float]]:
        """Embed many queries in as few API requests as possible (e.g. an
        evaluation set), instead of one request per query."""
        ...


def validate_embeddings(
    vectors: list[list[float]], expected_count: int, dimensions: int
) -> list[list[float]]:
    """Reject malformed provider output before it can reach the database.

    A wrong vector count would attach vectors to the wrong chunks; a wrong
    length would fail (or silently corrupt) the fixed-size vector column;
    NaN/infinite values break similarity search.
    """
    if len(vectors) != expected_count:
        raise EmbeddingProviderError(
            f"Embedding provider returned {len(vectors)} vectors "
            f"for {expected_count} texts."
        )
    for vector in vectors:
        if len(vector) != dimensions:
            raise EmbeddingProviderError(
                f"Embedding provider returned a {len(vector)}-dimensional vector; "
                f"expected {dimensions}."
            )
        if not all(
            isinstance(value, int | float) and math.isfinite(value) for value in vector
        ):
            raise EmbeddingProviderError(
                "Embedding provider returned non-numeric or non-finite values."
            )
    return vectors
