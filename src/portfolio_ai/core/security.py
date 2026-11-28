"""Interim admin authentication: a shared API key (see ADR-0005).

Admin endpoints require the ``X-Admin-API-Key`` header to match the
``ADMIN_API_KEY`` setting. This is a stop-gap until real user authentication
and authorisation are built; it is deliberately simple and fails closed.
"""

import secrets
from typing import Annotated

from fastapi import Depends, Security
from fastapi.security import APIKeyHeader

from portfolio_ai.core.config import Settings, get_settings
from portfolio_ai.core.exceptions import AdminApiDisabledError, InvalidAdminKeyError

# auto_error=False: we raise our own errors so responses use the standard
# error format. Declaring the header this way also adds an "Authorize" button
# to the Swagger UI at /docs.
admin_api_key_header = APIKeyHeader(
    name="X-Admin-API-Key",
    scheme_name="AdminApiKey",
    description="Interim admin API key (ADR-0005). Set ADMIN_API_KEY on the server.",
    auto_error=False,
)


def require_admin(
    api_key: Annotated[str | None, Security(admin_api_key_header)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> None:
    """FastAPI dependency: allow the request only with the correct admin key."""
    if settings.admin_api_key is None:
        # Fail closed: no key configured means nobody can use admin endpoints.
        raise AdminApiDisabledError()

    expected = settings.admin_api_key.get_secret_value().encode()
    # compare_digest takes the same time however many leading characters
    # match, so the key can't be guessed one character at a time by
    # measuring response times (a "timing attack").
    if api_key is None or not secrets.compare_digest(api_key.encode(), expected):
        raise InvalidAdminKeyError()
