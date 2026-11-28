"""Unit tests for embedding validation, the fake provider and the factory."""

import math

import pytest

from portfolio_ai.ai.embeddings import (
    EmbeddingNotConfiguredError,
    EmbeddingProviderError,
    FakeEmbeddingProvider,
    VoyageEmbeddingProvider,
    get_embedding_provider,
    validate_embeddings,
)


def _cosine(a: list[float], b: list[float]) -> float:
    return sum(x * y for x, y in zip(a, b, strict=True))


# ---------- validation ----------
def test_valid_embeddings_pass() -> None:
    assert validate_embeddings([[0.1, 0.2]], expected_count=1, dimensions=2)


@pytest.mark.parametrize(
    ("vectors", "match"),
    [
        ([[0.1, 0.2]], "1 vectors for 2 texts"),
        ([[0.1], [0.2]], "1-dimensional vector; expected 2"),
        ([[0.1, math.nan], [0.1, 0.2]], "non-finite"),
        ([[0.1, math.inf], [0.1, 0.2]], "non-finite"),
        ([[0.1, "x"], [0.1, 0.2]], "non-numeric"),
    ],
)
def test_invalid_embeddings_are_rejected(vectors: list, match: str) -> None:
    with pytest.raises(EmbeddingProviderError, match=match):
        validate_embeddings(vectors, expected_count=2, dimensions=2)


# ---------- fake provider ----------
def test_fake_provider_is_deterministic_and_normalised() -> None:
    provider = FakeEmbeddingProvider(dimensions=64)

    first = provider.embed_query("FastAPI experience")
    second = provider.embed_documents(["FastAPI experience"])[0]

    assert first == second
    assert len(first) == 64
    assert math.isclose(math.sqrt(sum(v * v for v in first)), 1.0)


def test_fake_provider_scores_shared_words_higher() -> None:
    provider = FakeEmbeddingProvider(dimensions=1024)
    query = provider.embed_query("FastAPI experience")
    related, unrelated = provider.embed_documents(
        ["Built a FastAPI service", "Captain of the table tennis club"]
    )

    assert _cosine(query, related) > _cosine(query, unrelated)


def test_fake_provider_handles_text_without_words() -> None:
    vector = FakeEmbeddingProvider(dimensions=8).embed_query("  ... ")

    assert vector == [1.0, 0, 0, 0, 0, 0, 0, 0]


# ---------- factory ----------
def test_factory_builds_fake_provider(make_settings) -> None:
    provider = get_embedding_provider(
        make_settings(embedding_provider="fake", embedding_dimensions=32)
    )

    assert isinstance(provider, FakeEmbeddingProvider)
    assert provider.dimensions == 32


def test_factory_requires_voyage_key(make_settings) -> None:
    with pytest.raises(EmbeddingNotConfiguredError):
        get_embedding_provider(make_settings(embedding_provider="voyage"))


def test_factory_builds_voyage_provider(make_settings) -> None:
    provider = get_embedding_provider(
        make_settings(embedding_provider="voyage", voyage_api_key="test-key")
    )

    assert isinstance(provider, VoyageEmbeddingProvider)
    assert (provider.model, provider.dimensions) == ("voyage-4", 1024)
