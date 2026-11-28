"""Voyage AI embedding client (https://docs.voyageai.com/reference/embeddings-api).

Written directly against the HTTP API with httpx (no vendor SDK), so every
behaviour is explicit and testable:

- **Batching:** texts are sent in batches of ``batch_size`` (Voyage allows up
  to 1,000 texts and, for voyage-4, 320K tokens per request).
- **Timeouts:** every request has a time limit.
- **Retries with exponential backoff + jitter** on rate limiting (429),
  server errors (500/502/503/504), timeouts and connection failures. Waits
  double each attempt (1s, 2s, 4s ...), with randomness so many clients don't
  retry in lock-step. A ``Retry-After`` header is honoured if present (Voyage
  doesn't document one, so backoff is the default).
- **No retries** on 400/401/403: repeating a bad or unauthorised request
  cannot succeed.
- **truncation=false:** an over-long text is an error, never silently cut,
  because truncated chunks would lose evidence.
- **Validation** of the vector count, length and values.

Errors are logged with details server-side; clients get a generic message.
"""

import logging
import random
import time
from collections.abc import Callable, Sequence
from typing import Literal

import httpx

from portfolio_ai.ai.embeddings.base import validate_embeddings
from portfolio_ai.ai.embeddings.exceptions import EmbeddingProviderError

logger = logging.getLogger(__name__)

VOYAGE_EMBEDDINGS_URL = "https://api.voyageai.com/v1/embeddings"
RETRYABLE_STATUS_CODES = {429, 500, 502, 503, 504}
BASE_BACKOFF_SECONDS = 1.0
MAX_BACKOFF_SECONDS = 20.0


class VoyageEmbeddingProvider:
    name = "voyage"

    def __init__(
        self,
        api_key: str,
        model: str,
        dimensions: int,
        batch_size: int = 128,
        timeout_seconds: float = 30.0,
        max_retries: int = 4,
        transport: httpx.BaseTransport | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self.model = model
        self.dimensions = dimensions
        self._api_key = api_key
        self._batch_size = batch_size
        self._timeout = timeout_seconds
        self._max_retries = max_retries
        # Injectable for tests: a mock transport instead of the network, and
        # a sleep function that doesn't actually wait.
        self._transport = transport
        self._sleep = sleep

    def embed_documents(self, texts: Sequence[str]) -> list[list[float]]:
        return self._embed(list(texts), input_type="document")

    def embed_query(self, text: str) -> list[float]:
        return self._embed([text], input_type="query")[0]

    def embed_queries(self, texts: Sequence[str]) -> list[list[float]]:
        return self._embed(list(texts), input_type="query")

    def _embed(
        self, texts: list[str], input_type: Literal["document", "query"]
    ) -> list[list[float]]:
        if not texts:
            return []
        vectors: list[list[float]] = []
        with httpx.Client(
            timeout=self._timeout,
            transport=self._transport,
            headers={"Authorization": f"Bearer {self._api_key}"},
        ) as client:
            for start in range(0, len(texts), self._batch_size):
                batch = texts[start : start + self._batch_size]
                vectors.extend(self._embed_batch(client, batch, input_type))
        return validate_embeddings(vectors, len(texts), self.dimensions)

    def _embed_batch(
        self, client: httpx.Client, batch: list[str], input_type: str
    ) -> list[list[float]]:
        payload = {
            "input": batch,
            "model": self.model,
            "input_type": input_type,
            "output_dimension": self.dimensions,
            "truncation": False,
        }

        for attempt in range(self._max_retries + 1):
            retry_after: float | None = None
            try:
                response = client.post(VOYAGE_EMBEDDINGS_URL, json=payload)
            except (httpx.TimeoutException, httpx.TransportError) as exc:
                reason = f"{type(exc).__name__}"
            else:
                if response.status_code == 200:
                    return self._parse(response, len(batch))
                if response.status_code not in RETRYABLE_STATUS_CODES:
                    self._raise_for_permanent_error(response)
                reason = f"HTTP {response.status_code}"
                retry_after = self._retry_after_seconds(response)

            if attempt == self._max_retries:
                logger.error(
                    "Voyage embeddings failed after %d attempts: %s",
                    attempt + 1,
                    reason,
                )
                raise EmbeddingProviderError(
                    "The embedding provider is unavailable or rate-limiting "
                    "requests. Please try again later."
                )
            delay = retry_after if retry_after is not None else self._backoff(attempt)
            logger.warning(
                "Voyage embeddings attempt %d failed (%s); retrying in %.1fs",
                attempt + 1,
                reason,
                delay,
            )
            self._sleep(delay)

        raise AssertionError("unreachable")  # the loop always returns or raises

    @staticmethod
    def _backoff(attempt: int) -> float:
        """Exponential backoff with "equal jitter": a random wait between half
        the cap and the cap. The cap doubles each attempt (1s, 2s, 4s ...) up
        to MAX_BACKOFF_SECONDS. Randomness spreads out retries from many
        clients; the lower bound guarantees a real pause."""
        cap = min(MAX_BACKOFF_SECONDS, BASE_BACKOFF_SECONDS * 2**attempt)
        return random.uniform(cap / 2, cap)

    @staticmethod
    def _retry_after_seconds(response: httpx.Response) -> float | None:
        value = response.headers.get("retry-after")
        if value is None:
            return None
        try:
            return min(max(float(value), 0.0), MAX_BACKOFF_SECONDS)
        except ValueError:
            return None  # an HTTP-date form we don't parse; fall back to backoff

    @staticmethod
    def _raise_for_permanent_error(response: httpx.Response) -> None:
        # The response body may echo request details; log a short excerpt only.
        logger.error(
            "Voyage embeddings request rejected: HTTP %d %s",
            response.status_code,
            response.text[:300],
        )
        if response.status_code in (401, 403):
            raise EmbeddingProviderError(
                "The embedding provider rejected our credentials. Check VOYAGE_API_KEY."
            )
        raise EmbeddingProviderError("The embedding provider rejected the request.")

    def _parse(self, response: httpx.Response, expected: int) -> list[list[float]]:
        try:
            data = response.json()["data"]
            ordered = sorted(data, key=lambda item: item["index"])
            vectors = [item["embedding"] for item in ordered]
        except (ValueError, KeyError, TypeError) as exc:
            raise EmbeddingProviderError(
                "The embedding provider returned an unexpected response."
            ) from exc
        return validate_embeddings(vectors, expected, self.dimensions)
