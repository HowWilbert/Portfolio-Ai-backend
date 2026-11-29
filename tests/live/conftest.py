"""Shared helpers for live tests (real external APIs, opt-in: pytest -m live).

Free API tiers have low rate limits, so live tests keep requests few and
optionally paced:

- LIVE_EVAL_MIN_INTERVAL_SECONDS: minimum seconds between embedding requests
  (Voyage accounts without a payment method need ~21).
- LIVE_EVAL_LLM_MIN_INTERVAL_SECONDS: minimum seconds between LLM requests
  (default 35, for Groq's free 8K tokens/minute at ~3.5K tokens per question).
"""

import io
import os
import time
from collections.abc import Sequence

import docx
import pytest
from pydantic import BaseModel

from portfolio_ai.ai.embeddings import EmbeddingProvider
from portfolio_ai.ai.llm import LLMProvider, LLMResult


class _Pacer:
    def __init__(self, min_interval: float) -> None:
        self.min_interval = min_interval
        self._last = 0.0

    def wait(self) -> None:
        delay = self._last + self.min_interval - time.monotonic()
        if self._last and delay > 0:
            time.sleep(delay)
        self._last = time.monotonic()


class EvaluationEmbeddingProvider:
    """Wraps the real embedding provider: questions are embedded up front in
    ONE request (``prepare_queries``) and answered from a cache afterwards;
    every API request is paced."""

    def __init__(self, inner: EmbeddingProvider) -> None:
        self.inner = inner
        self.name, self.model, self.dimensions = (
            inner.name,
            inner.model,
            inner.dimensions,
        )
        self._pacer = _Pacer(
            float(os.environ.get("LIVE_EVAL_MIN_INTERVAL_SECONDS", "0"))
        )
        self._cache: dict[str, list[float]] = {}

    def embed_documents(self, texts: Sequence[str]) -> list[list[float]]:
        self._pacer.wait()
        return self.inner.embed_documents(texts)

    def embed_queries(self, texts: Sequence[str]) -> list[list[float]]:
        self._pacer.wait()
        return self.inner.embed_queries(texts)

    def prepare_queries(self, questions: list[str]) -> None:
        self._cache.update(zip(questions, self.embed_queries(questions), strict=True))

    def embed_query(self, text: str) -> list[float]:
        if text in self._cache:
            return self._cache[text]
        return self.embed_queries([text])[0]


class PacedLLMProvider:
    """Wraps the real LLM provider, spacing out requests."""

    def __init__(self, inner: LLMProvider) -> None:
        self.inner = inner
        self.name, self.model = inner.name, inner.model
        self._pacer = _Pacer(
            float(os.environ.get("LIVE_EVAL_LLM_MIN_INTERVAL_SECONDS", "35"))
        )

    def generate_structured[OutputT: BaseModel](
        self, *, system: str, user: str, output_type: type[OutputT], schema_name: str
    ) -> LLMResult[OutputT]:
        self._pacer.wait()
        return self.inner.generate_structured(
            system=system, user=user, output_type=output_type, schema_name=schema_name
        )


def markdown_to_docx(markdown: str) -> bytes:
    """'# ' / '## ' lines become Word headings; other lines become paragraphs."""
    document = docx.Document()
    for line in markdown.splitlines():
        if line.startswith("## "):
            document.add_heading(line[3:], level=2)
        elif line.startswith("# "):
            document.add_heading(line[2:], level=1)
        elif line.strip():
            document.add_paragraph(line)
    buffer = io.BytesIO()
    document.save(buffer)
    return buffer.getvalue()


# Fixtures: test modules can't import conftest directly under importlib mode,
# so the helpers are handed to tests through fixtures.
@pytest.fixture
def evaluation_embeddings() -> type[EvaluationEmbeddingProvider]:
    return EvaluationEmbeddingProvider


@pytest.fixture
def paced_llm() -> type[PacedLLMProvider]:
    return PacedLLMProvider


@pytest.fixture
def docx_from_markdown():
    return markdown_to_docx
