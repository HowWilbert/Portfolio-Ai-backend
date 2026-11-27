"""Centralised application configuration.

Values are read from environment variables (and a local .env file in
development). Nothing else in the codebase should read os.environ directly.
"""

from functools import lru_cache

from pydantic import PostgresDsn
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Typed application settings loaded from the environment."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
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


@lru_cache
def get_settings() -> Settings:
    """Return the settings object, created once and reused."""
    return Settings()
