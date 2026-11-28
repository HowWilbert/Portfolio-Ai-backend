"""Unit tests for extracted-text normalisation."""

import pytest

from portfolio_ai.ingestion.normalize import normalize_text


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("ﬁle ﬂow", "file flow"),  # ligatures
        ("Python\u00a0and\u00a0SQL", "Python and SQL"),  # non-breaking spaces
        ("pipe\u00adline", "pipeline"),  # soft hyphen
        ("zero\u200bwidth", "zerowidth"),  # zero-width space
        ("bell\x07char", "bellchar"),  # control character
        ("line one\r\nline two\rline three", "line one\nline two\nline three"),
        ("too    many \t spaces", "too many spaces"),
        ("  padded line  ", "padded line"),
        (
            "• Built APIs\n◦ Nested point\n▪ Another",
            "- Built APIs\n- Nested point\n- Another",
        ),
        ("•", ""),  # a bullet alone on its line is dropped
        ("Experience\n•\nDocstribe AI", "Experience\n\nDocstribe AI"),
        ("para one\n\n\n\n\npara two", "para one\n\npara two"),
        ("end-to-end", "end-to-end"),  # real hyphens are kept
        ("R²", "R2"),  # documented NFKC side effect
    ],
)
def test_normalize_text(raw: str, expected: str) -> None:
    assert normalize_text(raw) == expected


def test_normalize_is_idempotent() -> None:
    raw = "  • ﬁrst\u00a0item \r\n\n\n\n◦ second\u200b  "
    once = normalize_text(raw)

    assert normalize_text(once) == once


def test_whitespace_only_becomes_empty() -> None:
    assert normalize_text(" \n\t \u00a0 \n") == ""
