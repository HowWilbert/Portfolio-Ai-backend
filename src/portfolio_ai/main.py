"""Application entry point: builds the FastAPI app and registers routers."""

from fastapi import FastAPI

from portfolio_ai.api.health import router as health_router
from portfolio_ai.api.v1.router import api_v1_router
from portfolio_ai.core.config import Settings, get_settings
from portfolio_ai.core.errors import register_error_handlers
from portfolio_ai.core.middleware import MULTIPART_OVERHEAD_BYTES, MaxBodySizeMiddleware


def create_app(settings: Settings | None = None) -> FastAPI:
    """Create and configure the FastAPI application.

    ``settings`` lets tests build an app with specific configuration (e.g. a
    smaller upload limit or no admin key). When given, it also replaces the
    ``get_settings`` dependency, so every route sees the same configuration.
    """
    app_settings = settings or get_settings()

    app = FastAPI(
        title=app_settings.app_name,
        version=app_settings.app_version,
        debug=app_settings.debug,
    )
    if settings is not None:
        app.dependency_overrides[get_settings] = lambda: settings

    register_error_handlers(app)
    app.add_middleware(
        MaxBodySizeMiddleware,
        max_body_size=app_settings.max_upload_size_bytes + MULTIPART_OVERHEAD_BYTES,
    )

    app.include_router(health_router)
    app.include_router(api_v1_router)

    return app


app = create_app()
