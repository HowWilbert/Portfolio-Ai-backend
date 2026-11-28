"""Unit tests for token counting."""

from portfolio_ai.ingestion.tokens import count_tokens, decode, encode


def test_counts_tokens() -> None:
    assert count_tokens("Portfolio AI") == 2
    assert count_tokens("") == 0


def test_special_token_text_is_treated_as_plain_text() -> None:
    """Untrusted documents may contain "<|endoftext|>"; tiktoken's default
    would raise. Our counter must not."""
    assert count_tokens("before <|endoftext|> after") > 0


def test_encode_decode_round_trip() -> None:
    text = "Built ETL pipelines (Python, SQL) processing ~3,000 records/day."

    assert decode(encode(text)) == text
