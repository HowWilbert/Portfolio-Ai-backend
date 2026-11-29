"""Application entry point: builds the FastAPI app and registers routers."""

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from portfolio_ai.api.health import router as health_router
from portfolio_ai.api.v1.router import api_v1_router
from portfolio_ai.core.config import Settings, get_settings
from portfolio_ai.core.errors import register_error_handlers
from portfolio_ai.core.logging import configure_logging
from portfolio_ai.core.middleware import MULTIPART_OVERHEAD_BYTES, MaxBodySizeMiddleware
from portfolio_ai.core.rate_limit import chat_rate_limiter


def create_app(settings: Settings | None = None) -> FastAPI:
    """Create and configure the FastAPI application.

    ``settings`` lets tests build an app with specific configuration (e.g. a
    smaller upload limit or no admin key). When given, it also replaces the
    ``get_settings`` dependency, so every route sees the same configuration.
    """
    app_settings = settings or get_settings()
    configure_logging(app_settings.log_level)

    app = FastAPI(
        title=app_settings.app_name,
        version=app_settings.app_version,
        debug=app_settings.debug,
    )
    if settings is not None:
        app.dependency_overrides[get_settings] = lambda: settings

    # One rate limiter per app (per process), shared by all chat requests.
    app.state.chat_rate_limiter = chat_rate_limiter(
        per_minute=app_settings.chat_rate_limit_per_minute,
        per_day=app_settings.chat_rate_limit_per_day,
        global_per_minute=app_settings.chat_global_rate_limit_per_minute,
    )

    register_error_handlers(app)
    app.add_middleware(
        MaxBodySizeMiddleware,
        max_body_size=app_settings.max_upload_size_bytes + MULTIPART_OVERHEAD_BYTES,
    )
    if app_settings.cors_origins:
        # Added last = outermost, so CORS headers are present on every
        # response, including errors from the body-size middleware.
        # Only Content-Type is allowed as a request header: browsers on these
        # origins can call the public chat, but not send X-Admin-API-Key.
        app.add_middleware(
            CORSMiddleware,
            allow_origins=app_settings.cors_origins,
            allow_methods=["GET", "POST"],
            allow_headers=["Content-Type"],
            allow_credentials=False,
        )

    app.include_router(health_router)
    app.include_router(api_v1_router)

    return app


app = create_app()
