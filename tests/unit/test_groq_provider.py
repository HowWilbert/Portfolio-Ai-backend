"""Unit tests for the Groq provider, using a mocked HTTP layer (no network)."""

import json
from collections.abc import Callable

import httpx
import pytest

from portfolio_ai.ai.llm import (
    FakeLLMProvider,
    GroqLLMProvider,
    LLMNotConfiguredError,
    LLMProviderError,
    LLMRateLimitedError,
    get_llm_provider,
)
from portfolio_ai.ai.prompts.grounded_answer import AnswerDraft

VALID = {"status": "not_found", "answer": "Not in the profile.", "evidence": []}


def _completion(content: str, finish_reason: str = "stop") -> dict:
    return {
        "id": "chatcmpl-1",
        "object": "chat.completion",
        "created": 0,
        "model": "openai/gpt-oss-120b",
        "choices": [
            {
                "index": 0,
                "finish_reason": finish_reason,
                "message": {"role": "assistant", "content": content},
            }
        ],
        "usage": {"prompt_tokens": 120, "completion_tokens": 30, "total_tokens": 150},
    }


def _provider(handler: Callable[[httpx.Request], httpx.Response], requests: list):
    def record(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return handler(request)

    return GroqLLMProvider(
        api_key="test-key",
        model="openai/gpt-oss-120b",
        reasoning_effort="low",
        temperature=0.5,
        max_output_tokens=2048,
        max_retries=0,
        http_client=httpx.Client(transport=httpx.MockTransport(record)),
    )


def _generate(provider: GroqLLMProvider):
    return provider.generate_structured(
        system="SYSTEM",
        user="USER",
        output_type=AnswerDraft,
        schema_name="grounded_answer",
    )


def test_request_uses_strict_structured_output_and_reasoning_settings() -> None:
    requests: list[httpx.Request] = []
    provider = _provider(
        lambda r: httpx.Response(200, json=_completion(json.dumps(VALID))), requests
    )

    result = _generate(provider)

    body = json.loads(requests[0].content)
    assert requests[0].headers["authorization"] == "Bearer test-key"
    assert body["model"] == "openai/gpt-oss-120b"
    assert body["messages"] == [
        {"role": "system", "content": "SYSTEM"},
        {"role": "user", "content": "USER"},
    ]
    assert body["response_format"]["type"] == "json_schema"
    assert body["response_format"]["json_schema"]["strict"] is True
    assert body["response_format"]["json_schema"]["name"] == "grounded_answer"
    assert (
        body["response_format"]["json_schema"]["schema"]
        == AnswerDraft.model_json_schema()
    )
    assert body["reasoning_effort"] == "low"
    assert body["include_reasoning"] is False
    assert body["temperature"] == 0.5
    assert body["max_completion_tokens"] == 2048
    assert result.output.status == "not_found"
    assert (result.input_tokens, result.output_tokens) == (120, 30)


def test_truncated_output_is_an_error() -> None:
    provider = _provider(
        lambda r: httpx.Response(200, json=_completion('{"status": "answ', "length")),
        [],
    )

    with pytest.raises(LLMProviderError, match="cut off"):
        _generate(provider)


def test_output_not_matching_the_schema_is_an_error() -> None:
    provider = _provider(
        lambda r: httpx.Response(200, json=_completion('{"answer": "no status"}')), []
    )

    with pytest.raises(LLMProviderError, match="invalid response"):
        _generate(provider)


def test_rate_limit_maps_to_rate_limited_error() -> None:
    provider = _provider(
        lambda r: httpx.Response(429, json={"error": {"message": "rate limit"}}), []
    )

    with pytest.raises(LLMRateLimitedError):
        _generate(provider)


def test_bad_key_maps_to_provider_error_mentioning_the_setting() -> None:
    provider = _provider(
        lambda r: httpx.Response(401, json={"error": {"message": "invalid key"}}), []
    )

    with pytest.raises(LLMProviderError, match="GROQ_API_KEY"):
        _generate(provider)


def test_server_error_maps_to_provider_error() -> None:
    provider = _provider(
        lambda r: httpx.Response(500, json={"error": {"message": "x"}}), []
    )

    with pytest.raises(LLMProviderError):
        _generate(provider)


def test_connection_failure_maps_to_provider_error() -> None:
    def fail(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("unreachable", request=request)

    with pytest.raises(LLMProviderError, match="reach"):
        _generate(_provider(fail, []))


# ---------- factory ----------
def test_factory_builds_fake_provider(make_settings) -> None:
    assert isinstance(
        get_llm_provider(make_settings(llm_provider="fake")), FakeLLMProvider
    )


def test_factory_requires_groq_key(make_settings) -> None:
    with pytest.raises(LLMNotConfiguredError):
        get_llm_provider(make_settings(llm_provider="groq", groq_api_key=None))


def test_factory_builds_groq_provider(make_settings) -> None:
    provider = get_llm_provider(make_settings(llm_provider="groq", groq_api_key="k"))

    assert isinstance(provider, GroqLLMProvider)
    assert provider.model == "openai/gpt-oss-120b"
