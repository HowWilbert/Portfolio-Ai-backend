"""Centralised application configuration.

Values are read from environment variables (and a local .env file in
development). Nothing else in the codebase should read os.environ directly.
"""

from functools import lru_cache

from pydantic import Field, PostgresDsn, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Typed application settings loaded from the environment."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        # Treat `KEY=` (empty) as "not set", so the default applies. Without
        # this, an empty ADMIN_API_KEY would be the string "" and fail validation.
        env_ignore_empty=True,
    )

    # ---------- Application ----------
    app_name: str = "Portfolio AI"
    app_version: str = "0.1.0"
    environment: str = "development"
    debug: bool = False

    # ---------- Database ----------
    # Required, with no default: the app refuses to start without it, rather
    # than silently connecting to the wrong database.
    # Format: postgresql+psycopg://USER:PASSWORD@HOST:PORT/DATABASE
    database_url: PostgresDsn
    # Log every SQL statement SQLAlchemy sends. Useful for learning/debugging,
    # far too noisy for production.
    database_echo: bool = False

    # ---------- Admin access (interim, see ADR-0005) ----------
    # Shared secret required in the X-Admin-API-Key header by admin endpoints.
    # Unset = admin endpoints are disabled (fail closed). SecretStr keeps the
    # value out of logs and reprs. Minimum length rejects weak keys.
    admin_api_key: SecretStr | None = Field(default=None, min_length=32)

    # ---------- Document uploads (see docs/03-backend/DOCUMENT_INGESTION.md) ----------
    max_upload_size_mb: int = Field(default=10, gt=0)
    max_pdf_pages: int = Field(default=100, gt=0)
    # Total uncompressed size of a DOCX's contents. Guards against zip bombs.
    max_docx_uncompressed_mb: int = Field(default=50, gt=0)

    @property
    def max_upload_size_bytes(self) -> int:
        return self.max_upload_size_mb * 1024 * 1024

    @property
    def max_docx_uncompressed_bytes(self) -> int:
        return self.max_docx_uncompressed_mb * 1024 * 1024


@lru_cache
def get_settings() -> Settings:
    """Return the settings object, created once and reused."""
    return Settings()
