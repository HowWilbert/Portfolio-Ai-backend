"""Shared pytest fixtures, available to every test automatically."""

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from portfolio_ai.db.session import get_session_factory
from portfolio_ai.main import create_app


@pytest.fixture
def client() -> Iterator[TestClient]:
    """A test client wrapping a freshly built application.

    Requests go straight into the app in memory; no server or port is needed.
    """
    with TestClient(create_app()) as test_client:
        yield test_client


@pytest.fixture
def db_session() -> Iterator[Session]:
    """A database session that is always rolled back after the test.

    Requires the local database to be running (`docker compose up -d`) and
    migrated (`uv run alembic upgrade head`).
    """
    with get_session_factory()() as session:
        yield session
        session.rollback()
