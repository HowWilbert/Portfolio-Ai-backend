"""The contract every LLM provider follows (handoff Milestone 8: "implement a
provider abstraction").

The application asks for *structured* output only: the caller passes a
Pydantic model, the provider forces the LLM to return JSON matching it, and
returns a validated instance. Free-form text never reaches the answer service,
so there is nothing to parse with fragile string handling. See ADR-0009.

(``[OutputT: BaseModel]`` is Python 3.12+ generic syntax: "any Pydantic model
type, and the result has that same type".)
"""

from dataclasses import dataclass
from typing import Protocol

from pydantic import BaseModel


@dataclass(frozen=True, slots=True)
class LLMResult[OutputT: BaseModel]:
    output: OutputT
    model: str
    input_tokens: int | None = None
    output_tokens: int | None = None


class LLMProvider(Protocol):
    name: str  # e.g. "groq"
    model: str  # e.g. "openai/gpt-oss-120b"

    def generate_structured[OutputT: BaseModel](
        self,
        *,
        system: str,
        user: str,
        output_type: type[OutputT],
        schema_name: str,
    ) -> LLMResult[OutputT]:
        """Return the LLM's answer as a validated ``output_type`` instance.

        ``system`` carries the operator's instructions; ``user`` carries the
        question and context. Raises LLMProviderError / LLMRateLimitedError
        from ai/llm/exceptions.py, never provider-specific exceptions.
        """
        ...
