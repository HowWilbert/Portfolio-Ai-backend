"""A scripted LLM provider for tests and offline development.

Returns whatever its ``responder`` produces for the given prompts, and records
every call, so tests can check both what was sent and how the application
handles a given answer (e.g. a fabricated quote). Never for production.
"""

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from pydantic import BaseModel

from portfolio_ai.ai.llm.base import LLMResult

Responder = Callable[[str, str], BaseModel | dict[str, Any]]


def _not_found(system: str, user: str) -> dict[str, Any]:
    return {
        "status": "not_found",
        "answer": "The candidate's profile does not contain this information.",
        "evidence": [],
    }


@dataclass
class FakeCall:
    system: str
    user: str
    schema_name: str


@dataclass
class FakeLLMProvider:
    responder: Responder = _not_found
    model: str = "fake-llm"
    name: str = "fake"
    calls: list[FakeCall] = field(default_factory=list)

    def generate_structured[OutputT: BaseModel](
        self,
        *,
        system: str,
        user: str,
        output_type: type[OutputT],
        schema_name: str,
    ) -> LLMResult[OutputT]:
        self.calls.append(FakeCall(system, user, schema_name))
        raw = self.responder(system, user)
        data = raw.model_dump() if isinstance(raw, BaseModel) else raw
        return LLMResult(output=output_type.model_validate(data), model=self.model)
