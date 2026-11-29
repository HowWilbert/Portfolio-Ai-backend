"""LLM provider for Groq (official ``groq`` SDK). Default model: openai/gpt-oss-120b.

- **Structured output** with ``response_format`` type ``json_schema`` and
  ``strict: true``: Groq uses constrained decoding, so the reply always
  matches the schema (https://console.groq.com/docs/structured-outputs).
  The schema comes from the Pydantic model; strict mode needs every field
  required and ``additionalProperties: false`` (Pydantic's ``extra="forbid"``).
- **Reasoning:** gpt-oss reasons before answering; ``reasoning_effort``
  controls how much, and ``include_reasoning=False`` keeps the reasoning text
  out of the response (we only want the answer).
- **Retries:** the SDK retries connection errors, 408, 409, 429 and 5xx with
  backoff (``max_retries``). Remaining failures are mapped to our errors.
- Request/response bodies are never logged in full (they contain profile data).
"""

import logging

import groq
import httpx
from pydantic import BaseModel, ValidationError

from portfolio_ai.ai.llm.base import LLMResult
from portfolio_ai.ai.llm.exceptions import LLMProviderError, LLMRateLimitedError

logger = logging.getLogger(__name__)


class GroqLLMProvider:
    name = "groq"

    def __init__(
        self,
        *,
        api_key: str,
        model: str,
        reasoning_effort: str = "low",
        temperature: float = 0.5,
        max_output_tokens: int = 2048,
        timeout_seconds: float = 60.0,
        max_retries: int = 2,
        http_client: httpx.Client | None = None,  # injectable for tests
    ) -> None:
        self.model = model
        self._reasoning_effort = reasoning_effort
        self._temperature = temperature
        self._max_output_tokens = max_output_tokens
        self._client = groq.Groq(
            api_key=api_key,
            timeout=timeout_seconds,
            max_retries=max_retries,
            http_client=http_client,
        )

    def generate_structured[OutputT: BaseModel](
        self,
        *,
        system: str,
        user: str,
        output_type: type[OutputT],
        schema_name: str,
    ) -> LLMResult[OutputT]:
        try:
            completion = self._client.chat.completions.create(
                model=self.model,
                messages=[
                    {"role": "system", "content": system},
                    {"role": "user", "content": user},
                ],
                response_format={
                    "type": "json_schema",
                    "json_schema": {
                        "name": schema_name,
                        "strict": True,
                        "schema": output_type.model_json_schema(),
                    },
                },
                reasoning_effort=self._reasoning_effort,
                include_reasoning=False,
                temperature=self._temperature,
                max_completion_tokens=self._max_output_tokens,
            )
        # Most specific first: RateLimit/Authentication are APIStatusErrors,
        # APITimeoutError is an APIConnectionError.
        except groq.RateLimitError as exc:
            logger.warning(
                "Groq rate limit reached (after SDK retries): %s", exc.message
            )
            raise LLMRateLimitedError() from exc
        except groq.AuthenticationError as exc:
            logger.error("Groq rejected the API key")
            raise LLMProviderError(
                "The answer service rejected our credentials. Check GROQ_API_KEY."
            ) from exc
        except groq.APITimeoutError as exc:
            logger.error("Groq request timed out")
            raise LLMProviderError("The answer service timed out.") from exc
        except groq.APIConnectionError as exc:
            logger.error("Could not connect to Groq: %s", type(exc).__name__)
            raise LLMProviderError("Could not reach the answer service.") from exc
        except groq.APIStatusError as exc:
            logger.error(
                "Groq error HTTP %d: %s", exc.status_code, str(exc.message)[:300]
            )
            raise LLMProviderError() from exc

        choice = completion.choices[0]
        if choice.finish_reason == "length":
            # Reasoning plus answer exceeded max_completion_tokens: the JSON
            # would be cut off, so treat it as a failure, never parse it.
            logger.error("Groq output truncated (finish_reason=length)")
            raise LLMProviderError("The answer was too long and was cut off.")

        try:
            output = output_type.model_validate_json(choice.message.content or "")
        except ValidationError as exc:
            logger.error("Groq returned output not matching %s", schema_name)
            raise LLMProviderError(
                "The answer service returned an invalid response."
            ) from exc

        usage = completion.usage
        return LLMResult(
            output=output,
            model=completion.model or self.model,
            input_tokens=usage.prompt_tokens if usage else None,
            output_tokens=usage.completion_tokens if usage else None,
        )
