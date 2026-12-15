"""Tests for the Foundry Core health endpoint."""

from fastapi.testclient import TestClient

from foundry_core.main import app

client = TestClient(app)


def test_health_endpoint_returns_successful_response() -> None:
    """The health endpoint should return a successful health response."""

    response = client.get("/api/v1/health")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "service": "foundry-core",
        "version": "0.1.0",
    }


def test_openapi_documentation_is_available() -> None:
    """The OpenAPI schema should be accessible."""

    response = client.get("/openapi.json")

    assert response.status_code == 200
    assert response.json()["info"]["title"] == "AI Foundry Core"