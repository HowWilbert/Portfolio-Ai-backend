"""Unit tests for the Voyage client, using a mocked HTTP layer.

httpx.MockTransport intercepts requests, so no network or API key is needed,
and an injected sleep function records waits instead of actually sleeping.
"""

import json
from collections.abc import Callable

import httpx
import pytest

from portfolio_ai.ai.embeddings import EmbeddingProviderError, VoyageEmbeddingProvider

DIMS = 4


def _vector(i: int) -> list[float]:
    return [float(i)] * DIMS


def _ok(texts: list[str], dims: int = DIMS, reverse: bool = False) -> httpx.Response:
    data = [
        {"object": "embedding", "embedding": [0.5] * dims, "index": i}
        for i in range(len(texts))
    ]
    if reverse:
        data.reverse()  # the API may return items in any order
    return httpx.Response(
        200,
        json={
            "object": "list",
            "data": data,
            "model": "voyage-4",
            "usage": {"total_tokens": 1},
        },
    )


class Recorder:
    """Collects requests and plays back a scripted list of responses."""

    def __init__(self, responses: list[Callable[[httpx.Request], httpx.Response]]):
        self.responses = responses
        self.requests: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        return self.responses[min(len(self.requests), len(self.responses)) - 1](request)

    def payload(self, n: int = 0) -> dict:
        return json.loads(self.requests[n].content)


def _provider(recorder: Recorder, sleeps: list[float] | None = None, **kwargs):
    return VoyageEmbeddingProvider(
        api_key="secret-key",
        model="voyage-4",
        dimensions=DIMS,
        transport=httpx.MockTransport(recorder),
        sleep=(sleeps.append if sleeps is not None else lambda _: None),
        **kwargs,
    )


def _echo_ok(request: httpx.Request) -> httpx.Response:
    return _ok(json.loads(request.content)["input"])


def test_document_request_payload_and_auth() -> None:
    recorder = Recorder([_echo_ok])

    vectors = _provider(recorder).embed_documents(["a", "b"])

    assert len(vectors) == 2
    request = recorder.requests[0]
    assert str(request.url) == "https://api.voyageai.com/v1/embeddings"
    assert request.headers["authorization"] == "Bearer secret-key"
    assert recorder.payload() == {
        "input": ["a", "b"],
        "model": "voyage-4",
        "input_type": "document",
        "output_dimension": DIMS,
        "truncation": False,
    }


def test_query_uses_query_input_type() -> None:
    recorder = Recorder([_echo_ok])

    vector = _provider(recorder).embed_query("FastAPI experience?")

    assert len(vector) == DIMS
    assert recorder.payload()["input_type"] == "query"


def test_texts_are_sent_in_batches_preserving_order() -> None:
    def respond(request: httpx.Request) -> httpx.Response:
        texts = json.loads(request.content)["input"]
        data = [{"embedding": _vector(int(t)), "index": i} for i, t in enumerate(texts)]
        return httpx.Response(200, json={"data": data})

    recorder = Recorder([respond])
    vectors = _provider(recorder, batch_size=2).embed_documents(
        ["1", "2", "3", "4", "5"]
    )

    assert [len(json.loads(r.content)["input"]) for r in recorder.requests] == [2, 2, 1]
    assert vectors == [_vector(i) for i in range(1, 6)]


def test_results_are_reordered_by_index() -> None:
    def respond(request: httpx.Request) -> httpx.Response:
        data = [
            {"embedding": _vector(2), "index": 1},
            {"embedding": _vector(1), "index": 0},
        ]
        return httpx.Response(200, json={"data": data})

    assert _provider(Recorder([respond])).embed_documents(["a", "b"]) == [
        _vector(1),
        _vector(2),
    ]


def test_empty_input_makes_no_request() -> None:
    recorder = Recorder([_echo_ok])

    assert _provider(recorder).embed_documents([]) == []
    assert recorder.requests == []


# ---------- retries ----------
def test_rate_limit_is_retried_with_backoff() -> None:
    sleeps: list[float] = []
    recorder = Recorder([lambda r: httpx.Response(429), _echo_ok])

    vectors = _provider(recorder, sleeps).embed_documents(["a"])

    assert len(vectors) == 1
    assert len(recorder.requests) == 2
    assert len(sleeps) == 1 and 0.5 <= sleeps[0] <= 1.0  # first backoff: 0.5-1s


def test_retry_after_header_is_honoured() -> None:
    sleeps: list[float] = []
    recorder = Recorder(
        [lambda r: httpx.Response(503, headers={"Retry-After": "3"}), _echo_ok]
    )

    _provider(recorder, sleeps).embed_documents(["a"])

    assert sleeps == [3.0]


def test_backoff_grows_exponentially() -> None:
    sleeps: list[float] = []
    recorder = Recorder([lambda r: httpx.Response(500)] * 4 + [_echo_ok])

    _provider(recorder, sleeps, max_retries=4).embed_documents(["a"])

    caps = [1, 2, 4, 8]
    assert all(cap / 2 <= wait <= cap for wait, cap in zip(sleeps, caps, strict=True))


def test_gives_up_after_max_retries() -> None:
    recorder = Recorder([lambda r: httpx.Response(502)])

    with pytest.raises(EmbeddingProviderError, match="unavailable or rate-limiting"):
        _provider(recorder, max_retries=2).embed_documents(["a"])
    assert len(recorder.requests) == 3  # 1 attempt + 2 retries


def test_timeout_is_retried() -> None:
    def time_out(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("timed out", request=request)

    recorder = Recorder([time_out, _echo_ok])

    assert len(_provider(recorder).embed_documents(["a"])) == 1
    assert len(recorder.requests) == 2


@pytest.mark.parametrize(
    ("status", "match"),
    [(401, "VOYAGE_API_KEY"), (403, "VOYAGE_API_KEY"), (400, "rejected the request")],
)
def test_permanent_errors_are_not_retried(status: int, match: str) -> None:
    recorder = Recorder([lambda r: httpx.Response(status, json={"detail": "bad"})])

    with pytest.raises(EmbeddingProviderError, match=match):
        _provider(recorder).embed_documents(["a"])
    assert len(recorder.requests) == 1


# ---------- response validation ----------
def test_wrong_dimension_is_rejected() -> None:
    recorder = Recorder([lambda r: _ok(["a"], dims=DIMS + 1)])

    with pytest.raises(EmbeddingProviderError, match="expected 4"):
        _provider(recorder).embed_documents(["a"])


def test_malformed_response_is_rejected() -> None:
    recorder = Recorder([lambda r: httpx.Response(200, json={"unexpected": True})])

    with pytest.raises(EmbeddingProviderError, match="unexpected response"):
        _provider(recorder).embed_documents(["a"])


def test_missing_vectors_are_rejected() -> None:
    recorder = Recorder([lambda r: _ok(["only one"])])

    with pytest.raises(EmbeddingProviderError, match="1 vectors for 2 texts"):
        _provider(recorder).embed_documents(["a", "b"])


def test_many_queries_are_embedded_in_one_request() -> None:
    recorder = Recorder([_echo_ok])

    vectors = _provider(recorder).embed_queries(["q1", "q2", "q3"])

    assert len(vectors) == 3
    assert len(recorder.requests) == 1
    assert recorder.payload()["input_type"] == "query"
    assert recorder.payload()["input"] == ["q1", "q2", "q3"]
