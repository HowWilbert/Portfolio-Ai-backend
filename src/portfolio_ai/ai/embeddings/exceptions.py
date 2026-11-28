"""Errors raised when generating embeddings."""

from portfolio_ai.core.exceptions import AppError


class EmbeddingNotConfiguredError(AppError):
    status_code = 503
    code = "embedding_not_configured"
    default_message = (
        "Embeddings are not configured: set VOYAGE_API_KEY, or use "
        "EMBEDDING_PROVIDER=fake for offline development."
    )


class EmbeddingProviderError(AppError):
    """The external embedding service failed or returned invalid output.

    502 Bad Gateway: our server is fine, but a service it depends on failed.
    """

    status_code = 502
    code = "embedding_provider_error"
    default_message = "The embedding provider failed. Please try again later."
