"""LLM providers, selected by configuration (LLM_PROVIDER)."""

from portfolio_ai.ai.llm.base import LLMProvider, LLMResult
from portfolio_ai.ai.llm.exceptions import (
    LLMNotConfiguredError,
    LLMProviderError,
    LLMRateLimitedError,
)
from portfolio_ai.ai.llm.fake import FakeLLMProvider
from portfolio_ai.ai.llm.groq_provider import GroqLLMProvider
from portfolio_ai.core.config import Settings


def get_llm_provider(settings: Settings) -> LLMProvider:
    """Build the configured provider. Raises LLMNotConfiguredError if the real
    provider is selected without an API key (never silently fakes answers)."""
    if settings.llm_provider == "fake":
        return FakeLLMProvider()

    if settings.groq_api_key is None:
        raise LLMNotConfiguredError()
    return GroqLLMProvider(
        api_key=settings.groq_api_key.get_secret_value(),
        model=settings.llm_model,
        reasoning_effort=settings.llm_reasoning_effort,
        temperature=settings.llm_temperature,
        max_output_tokens=settings.llm_max_output_tokens,
        timeout_seconds=settings.llm_timeout_seconds,
        max_retries=settings.llm_max_retries,
    )


__all__ = [
    "FakeLLMProvider",
    "GroqLLMProvider",
    "LLMNotConfiguredError",
    "LLMProvider",
    "LLMProviderError",
    "LLMRateLimitedError",
    "LLMResult",
    "get_llm_provider",
]
