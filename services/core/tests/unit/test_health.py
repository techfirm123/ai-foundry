"""Tests for the health API."""

from fastapi.testclient import TestClient

from foundry_core import __version__
from foundry_core.config.settings import Settings
from foundry_core.main import create_app


def test_health_endpoint_returns_successful_response() -> None:
    """Health endpoint returns the expected service information."""

    application = create_app(
        Settings(
            _env_file=None,
            environment="test",
            runtime_token=None,
        )
    )

    with TestClient(application) as client:
        response = client.get("/api/v1/health")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "service": "foundry-core",
        "version": __version__,
    }


def test_openapi_documentation_is_available() -> None:
    """OpenAPI documentation is available."""

    application = create_app(
        Settings(
            _env_file=None,
            environment="test",
            runtime_token=None,
        )
    )

    with TestClient(application) as client:
        response = client.get("/openapi.json")

    assert response.status_code == 200
    assert response.json()["info"]["title"] == "AI Foundry Core"
    assert response.json()["info"]["version"] == __version__


def test_application_uses_injected_settings() -> None:
    """Application factory accepts explicit configuration."""

    settings = Settings(
        _env_file=None,
        app_name="Foundry Test Instance",
        environment="test",
        runtime_token=None,
    )

    application = create_app(settings)

    assert application.title == "Foundry Test Instance"
