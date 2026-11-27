"""Health-check route used by developers and hosting platforms."""

from fastapi import APIRouter

from portfolio_ai.core.config import get_settings
from portfolio_ai.schemas.health import HealthResponse

router = APIRouter(tags=["health"])


@router.get("/health", response_model=HealthResponse)
def health_check() -> HealthResponse:
    """Report that the application process is running."""
    settings = get_settings()
    return HealthResponse(status="healthy", application=settings.app_name)
