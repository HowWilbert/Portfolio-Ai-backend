"""Errors raised when generating answers with an LLM."""

from portfolio_ai.core.exceptions import AppError


class LLMNotConfiguredError(AppError):
    status_code = 503
    code = "llm_not_configured"
    default_message = (
        "Answer generation is not configured: set GROQ_API_KEY, or use "
        "LLM_PROVIDER=fake for offline development."
    )


class LLMRateLimitedError(AppError):
    """The LLM provider is rate-limiting us (too many requests or tokens per
    minute). Temporary: the same request may succeed shortly."""

    status_code = 503
    code = "llm_rate_limited"
    default_message = (
        "The answer service is busy right now. Please try again in a minute."
    )

    def __init__(self, message: str | None = None) -> None:
        # Provider limits are per minute: tell clients when to retry.
        super().__init__(message, headers={"Retry-After": "60"})


class LLMProviderError(AppError):
    """The LLM provider failed or returned unusable output (502: a service we
    depend on failed, not our server)."""

    status_code = 502
    code = "llm_provider_error"
    default_message = "The answer service failed. Please try again later."
