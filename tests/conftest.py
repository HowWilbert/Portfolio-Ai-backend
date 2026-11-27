"""Shared pytest fixtures, available to every test automatically."""

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from portfolio_ai.main import create_app


@pytest.fixture
def client() -> Iterator[TestClient]:
    """A test client wrapping a freshly built application.

    Requests go straight into the app in memory; no server or port is needed.
    """
    with TestClient(create_app()) as test_client:
        yield test_client
