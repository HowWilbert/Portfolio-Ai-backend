"""Application error base class and cross-cutting errors.

Every expected failure is raised as an ``AppError`` subclass carrying:

- ``code``: a stable, machine-readable identifier clients can rely on
  (e.g. ``"unsupported_file_type"``),
- ``message``: a human-readable explanation that is safe to show users,
- ``status_code``: the HTTP status the API returns for it.

The API turns these into the standard error response (see core/errors.py and
docs/06-api/API_SPECIFICATION.md). Keeping the HTTP status on the exception is
a pragmatic trade-off: it couples errors slightly to HTTP, but keeps every
error's code, message and status defined in one place.
"""


class AppError(Exception):
    """Base class for expected, client-facing errors."""

    status_code: int = 500
    code: str = "internal_error"
    default_message: str = "An unexpected error occurred."

    def __init__(
        self, message: str | None = None, *, headers: dict[str, str] | None = None
    ) -> None:
        self.message = message or self.default_message
        # Extra HTTP response headers, e.g. Retry-After for rate limiting.
        self.headers = headers
        super().__init__(self.message)


class AdminApiDisabledError(AppError):
    status_code = 503
    code = "admin_api_disabled"
    default_message = "Admin endpoints are disabled: no ADMIN_API_KEY is configured."


class InvalidAdminKeyError(AppError):
    status_code = 401
    code = "invalid_admin_key"
    default_message = "A valid X-Admin-API-Key header is required."


class NotFoundError(AppError):
    status_code = 404
    code = "not_found"
    default_message = "The requested resource was not found."


class ConflictError(AppError):
    status_code = 409
    code = "conflict"
    default_message = "The request conflicts with existing data."
