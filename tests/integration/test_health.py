"""Integration tests for the health-check endpoint and API documentation."""

from fastapi.testclient import TestClient

from portfolio_ai.core.config import get_settings


def test_health_returns_healthy_status(client: TestClient) -> None:
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {
        "status": "healthy",
        "application": get_settings().app_name,
    }


def test_swagger_docs_are_available(client: TestClient) -> None:
    response = client.get("/docs")

    assert response.status_code == 200
    assert "swagger" in response.text.lower()
