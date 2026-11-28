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

import json
from collections.abc import Iterator
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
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
