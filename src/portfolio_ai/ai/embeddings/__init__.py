"""Embedding providers, selected by configuration (EMBEDDING_PROVIDER)."""

from portfolio_ai.ai.embeddings.base import EmbeddingProvider, validate_embeddings
from portfolio_ai.ai.embeddings.exceptions import (
    EmbeddingNotConfiguredError,
    EmbeddingProviderError,
)
from portfolio_ai.ai.embeddings.fake import FakeEmbeddingProvider
from portfolio_ai.ai.embeddings.voyage import VoyageEmbeddingProvider
from portfolio_ai.core.config import Settings


def get_embedding_provider(settings: Settings) -> EmbeddingProvider:
    """Build the configured provider. Raises EmbeddingNotConfiguredError if the
    real provider is selected but has no API key (fail clearly, never fall
    back to fake embeddings silently)."""
    if settings.embedding_provider == "fake":
        return FakeEmbeddingProvider(dimensions=settings.embedding_dimensions)

    if settings.voyage_api_key is None:
        raise EmbeddingNotConfiguredError()
    return VoyageEmbeddingProvider(
        api_key=settings.voyage_api_key.get_secret_value(),
        model=settings.embedding_model,
        dimensions=settings.embedding_dimensions,
        batch_size=settings.embedding_batch_size,
        timeout_seconds=settings.embedding_timeout_seconds,
        max_retries=settings.embedding_max_retries,
    )


__all__ = [
    "EmbeddingNotConfiguredError",
    "EmbeddingProvider",
    "EmbeddingProviderError",
    "FakeEmbeddingProvider",
    "VoyageEmbeddingProvider",
    "get_embedding_provider",
    "validate_embeddings",
]
