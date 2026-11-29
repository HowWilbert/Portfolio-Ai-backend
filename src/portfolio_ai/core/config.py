"""Centralised application configuration.

Values are read from environment variables (and a local .env file in
development). Nothing else in the codebase should read os.environ directly.
"""

import uuid
from functools import lru_cache
from typing import Literal, Self
from urllib.parse import urlsplit

from pydantic import Field, PostgresDsn, SecretStr, field_validator, model_validator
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
    # Level for the application's own logs (core/logging.py).
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"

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

    # ---------- Chunking (see docs/05-ai-engine/RAG_ARCHITECTURE.md) ----------
    chunk_max_tokens: int = Field(default=400, ge=50)
    chunk_overlap_tokens: int = Field(default=60, ge=0)

    # ---------- Embeddings (see ADR-0006) ----------
    # "fake" = deterministic local vectors for tests and offline development.
    embedding_provider: Literal["voyage", "fake"] = "voyage"
    embedding_model: str = "voyage-4"
    # Fixed by the model choice; also fixes the pgvector column size (Milestone 6).
    embedding_dimensions: int = Field(default=1024, gt=0)
    voyage_api_key: SecretStr | None = None
    # Texts per API request. Voyage allows 1,000 texts / 320K tokens per request
    # for voyage-4; 128 chunks of <= 400 tokens stays far below both.
    embedding_batch_size: int = Field(default=128, gt=0, le=1000)
    embedding_timeout_seconds: float = Field(default=30.0, gt=0)
    embedding_max_retries: int = Field(default=4, ge=0)

    # ---------- Retrieval (see docs/05-ai-engine/RAG_ARCHITECTURE.md) ----------
    # How many chunks to return at most.
    retrieval_top_k: int = Field(default=5, ge=1, le=20)
    # Minimum cosine similarity (0-1) for a chunk to count as relevant.
    # A noise floor, not an answerability test: calibrated for voyage-4 by the
    # retrieval evaluation (ADR-0008). Model-specific; re-measure if it changes.
    retrieval_min_similarity: float = Field(default=0.25, ge=0.0, le=1.0)

    # ---------- LLM answer generation (see ADR-0009) ----------
    # "fake" = scripted answers for tests and offline development.
    llm_provider: Literal["groq", "fake"] = "groq"
    llm_model: str = "openai/gpt-oss-120b"
    groq_api_key: SecretStr | None = None
    # gpt-oss reasoning depth: more reasoning = slower and more tokens.
    llm_reasoning_effort: Literal["low", "medium", "high"] = "low"
    # Groq recommends 0.5-0.7 for gpt-oss; the low end favours consistency.
    llm_temperature: float = Field(default=0.5, ge=0.0, le=2.0)
    # Reasoning and the JSON answer share this budget (Groq's default of 1024
    # can be too low for reasoning models).
    llm_max_output_tokens: int = Field(default=2048, ge=256, le=8192)
    llm_timeout_seconds: float = Field(default=60.0, gt=0)
    llm_max_retries: int = Field(default=2, ge=0)

    # ---------- Public chat (see ADR-0010) ----------
    # The candidate the public chat answers about (MVP: one candidate).
    # Unset = the public chat returns 503 chat_unavailable (fails closed).
    public_candidate_id: uuid.UUID | None = None
    # In-memory rate limits (per server process). Per visitor = per client IP.
    chat_rate_limit_per_minute: int = Field(default=5, ge=1)
    chat_rate_limit_per_day: int = Field(default=50, ge=1)
    # Across all visitors. Default matches Groq's free tier (~2 questions/min);
    # raise it if the Groq plan is upgraded.
    chat_global_rate_limit_per_minute: int = Field(default=2, ge=1)

    # ---------- CORS ----------
    # Comma-separated browser origins allowed to call the API, e.g.
    # "https://portfolio-ai.vercel.app,http://localhost:3000". Empty = none.
    cors_allowed_origins: str = ""

    @field_validator("cors_allowed_origins")
    @classmethod
    def _check_origins(cls, value: str) -> str:
        for origin in (o.strip() for o in value.split(",") if o.strip()):
            parts = urlsplit(origin)
            if (
                parts.scheme not in ("http", "https")
                or not parts.netloc
                or (parts.path not in ("", "/"))
            ):
                raise ValueError(
                    f"Invalid CORS origin {origin!r}: use scheme://host[:port], "
                    "e.g. https://example.com"
                )
        return value

    @property
    def cors_origins(self) -> list[str]:
        return [
            o.strip().rstrip("/")
            for o in self.cors_allowed_origins.split(",")
            if o.strip()
        ]

    @model_validator(mode="after")
    def _check_chunk_overlap(self) -> Self:
        if self.chunk_overlap_tokens >= self.chunk_max_tokens:
            raise ValueError("CHUNK_OVERLAP_TOKENS must be less than CHUNK_MAX_TOKENS")
        return self


@lru_cache
def get_settings() -> Settings:
    """Return the settings object, created once and reused."""
    return Settings()
