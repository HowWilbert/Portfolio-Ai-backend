"""The standard error response, documented in OpenAPI (/docs).

The actual responses are produced by core/errors.py; these models describe
their shape for API consumers.
"""

from typing import Any

from pydantic import BaseModel, Field


class ErrorDetail(BaseModel):
    code: str = Field(description="Stable machine-readable error code")
    message: str = Field(description="Human-readable explanation")
    details: list[dict[str, Any]] | None = Field(
        default=None, description="Per-field problems, for validation errors"
    )


class ErrorResponse(BaseModel):
    error: ErrorDetail
