"""Shared pytest fixtures, available to every test automatically.

Database isolation
------------------
Tests never touch the development database. The first test that needs the
database triggers ``test_engine``, which:

1. derives a test database name from DATABASE_URL (``portfolio_ai`` ->
   ``portfolio_ai_test``),
2. drops and recreates that database, so every run starts clean,
3. runs all Alembic migrations against it, so migrations are tested too.

Each test then gets a ``db_session`` wrapped in a transaction that is rolled
back afterwards, so tests cannot see or break each other's data. Tests that
don't request a database fixture (e.g. pure unit tests) don't need Docker.
"""

import io
import json
from collections.abc import Callable, Iterator
from pathlib import Path

import docx
import pypdf
import pytest
from alembic import command
from alembic.config import Config
from docx.document import Document as DocxDocument
from fastapi.testclient import TestClient
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from portfolio_ai.core.config import Settings, get_settings
from portfolio_ai.db.session import get_engine, get_session_factory
from portfolio_ai.main import create_app
from portfolio_ai.schemas.candidate_profile import CandidateProfileCreate

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SAMPLE_PROFILE_PATH = PROJECT_ROOT / "data" / "sample" / "candidate_profile.json"


@pytest.fixture
def sample_profile_data() -> dict:
    """The fictional sample profile as raw JSON data (a fresh copy per test)."""
    return json.loads(SAMPLE_PROFILE_PATH.read_text(encoding="utf-8"))


@pytest.fixture
def sample_profile(sample_profile_data: dict) -> CandidateProfileCreate:
    """The fictional sample profile, validated."""
    return CandidateProfileCreate.model_validate(sample_profile_data)


def _clear_cached_config() -> None:
    """Forget cached settings/engine so they are rebuilt from the environment."""
    get_settings.cache_clear()
    get_engine.cache_clear()
    get_session_factory.cache_clear()


@pytest.fixture(scope="session")
def alembic_config() -> Config:
    """Alembic configuration, independent of the directory pytest runs from."""
    return Config(str(PROJECT_ROOT / "alembic.ini"))


@pytest.fixture(scope="session")
def test_engine(alembic_config: Config) -> Iterator[Engine]:
    """Create a fresh, fully migrated test database for this test run."""
    dev_url = make_url(str(Settings().database_url))
    test_url = dev_url.set(database=f"{dev_url.database}_test")

    # Safety net: this fixture DROPS a database. Never let it touch one that
    # isn't clearly a test database.
    if not (test_url.database or "").endswith("_test"):
        raise RuntimeError(f"Refusing to recreate non-test database {test_url!r}")

    # CREATE/DROP DATABASE can't run inside a transaction, hence AUTOCOMMIT.
    # We connect to the server's built-in "postgres" database to do it.
    admin_engine = create_engine(
        dev_url.set(database="postgres"), isolation_level="AUTOCOMMIT"
    )
    with admin_engine.connect() as connection:
        connection.execute(
            text(f'DROP DATABASE IF EXISTS "{test_url.database}" WITH (FORCE)')
        )
        connection.execute(text(f'CREATE DATABASE "{test_url.database}"'))
    admin_engine.dispose()

    # Point the whole application (settings, engine, Alembic) at the test DB.
    with pytest.MonkeyPatch.context() as monkeypatch:
        monkeypatch.setenv(
            "DATABASE_URL", test_url.render_as_string(hide_password=False)
        )
        _clear_cached_config()

        command.upgrade(alembic_config, "head")

        engine = get_engine()
        yield engine
        engine.dispose()

    _clear_cached_config()


@pytest.fixture
def db_session(test_engine: Engine) -> Iterator[Session]:
    """A session whose changes are always rolled back after the test.

    The outer transaction is opened on the connection first. The session joins
    it using savepoints, so even code under test that calls
    ``session.commit()`` only commits a savepoint; the final rollback still
    undoes everything.
    """
    connection = test_engine.connect()
    transaction = connection.begin()
    session = Session(
        bind=connection,
        join_transaction_mode="create_savepoint",
        autoflush=False,
        expire_on_commit=False,
    )
    try:
        yield session
    finally:
        session.close()
        transaction.rollback()
        connection.close()


@pytest.fixture
def client() -> Iterator[TestClient]:
    """A test client wrapping a freshly built application.

    Requests go straight into the app in memory; no server or port is needed.
    """
    with TestClient(create_app()) as test_client:
        yield test_client


# ---------------------------------------------------------------------------
# Configuration and document factories (Milestone 4)
# ---------------------------------------------------------------------------
TEST_ADMIN_KEY = "test-admin-key-0123456789abcdefghijkl"  # >= 32 characters


@pytest.fixture
def make_settings() -> Callable[..., Settings]:
    """Build Settings that ignore the developer's .env file, so tests behave
    the same on every machine. Pass keyword arguments to override fields."""

    def _make(**overrides) -> Settings:
        values = {
            "database_url": "postgresql+psycopg://user:pass@localhost:5432/unused",
            "admin_api_key": TEST_ADMIN_KEY,
        }
        values.update(overrides)
        return Settings(_env_file=None, **values)

    return _make


def _build_pdf(page_texts: list[str]) -> bytes:
    """A minimal, valid PDF with one page per string (lines split on "\\n").

    An empty string produces a page with no text, like a scanned image.
    Written by hand so tests need no PDF-writing library.
    """
    page_ids = [4 + 2 * i for i in range(len(page_texts))]
    objects: dict[int, bytes] = {
        1: b"<< /Type /Catalog /Pages 2 0 R >>",
        2: (
            f"<< /Type /Pages /Kids [{' '.join(f'{p} 0 R' for p in page_ids)}] "
            f"/Count {len(page_texts)} >>"
        ).encode(),
        3: b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    }
    for page_id, page_text in zip(page_ids, page_texts, strict=True):
        operations = ["BT", "/F1 12 Tf", "14 TL", "72 720 Td"]
        for line in page_text.split("\n") if page_text else []:
            escaped = line.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
            operations.append(f"({escaped}) Tj T*")
        operations.append("ET")
        stream = "\n".join(operations).encode("latin-1")
        objects[page_id] = (
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            f"/Resources << /Font << /F1 3 0 R >> >> /Contents {page_id + 1} 0 R >>"
        ).encode()
        objects[page_id + 1] = (
            b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream"
        )

    output = bytearray(b"%PDF-1.4\n")
    offsets = {}
    for object_id in sorted(objects):
        offsets[object_id] = len(output)
        output += f"{object_id} 0 obj\n".encode() + objects[object_id] + b"\nendobj\n"
    xref_offset = len(output)
    size = max(objects) + 1
    output += f"xref\n0 {size}\n0000000000 65535 f \n".encode()
    output += b"".join(f"{offsets[i]:010d} 00000 n \n".encode() for i in range(1, size))
    output += (
        f"trailer\n<< /Size {size} /Root 1 0 R >>\nstartxref\n{xref_offset}\n%%EOF\n"
    ).encode()
    return bytes(output)


@pytest.fixture
def make_pdf() -> Callable[[list[str]], bytes]:
    return _build_pdf


@pytest.fixture
def make_encrypted_pdf() -> Callable[[], bytes]:
    def _make() -> bytes:
        writer = pypdf.PdfWriter(
            clone_from=pypdf.PdfReader(io.BytesIO(_build_pdf(["Secret"])))
        )
        writer.encrypt(user_password="secret", algorithm="RC4-128")
        buffer = io.BytesIO()
        writer.write(buffer)
        return buffer.getvalue()

    return _make


@pytest.fixture
def make_docx() -> Callable[..., bytes]:
    """Build a DOCX. ``build`` receives a python-docx Document to fill in."""

    def _make(build: Callable[[DocxDocument], None]) -> bytes:
        document = docx.Document()
        build(document)
        buffer = io.BytesIO()
        document.save(buffer)
        return buffer.getvalue()

    return _make
