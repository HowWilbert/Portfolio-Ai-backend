"""Application entry point: builds the FastAPI app and registers routers."""

from fastapi import FastAPI

from portfolio_ai.api.health import router as health_router
from portfolio_ai.core.config import get_settings


def create_app() -> FastAPI:
    """Create and configure the FastAPI application."""
    settings = get_settings()

    app = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        debug=settings.debug,
    )

    app.include_router(health_router)

    return app


app = create_app()
