"""Response schema for the health-check endpoint."""

from typing import Literal

from pydantic import BaseModel


# Json Structure of the health-check response
class HealthResponse(BaseModel):
    status: Literal["healthy"]
    application: str
