"""Tests for inference provider API routes."""

import httpx
from fastapi.testclient import TestClient

from foundry_core.config.settings import Settings
from foundry_core.main import create_app
from foundry_core.providers.ollama import OllamaProvider

TEST_TOKEN = "test-runtime-token-0123456789abcdef"


def create_client(transport: httpx.AsyncBaseTransport) -> TestClient:
    """Create an authenticated test client with a mocked Ollama service."""

    settings = Settings(
        _env_file=None,
        environment="test",
        runtime_token=TEST_TOKEN,
    )

    application = create_app(settings)
    application.state.ollama_provider = OllamaProvider(
        base_url=settings.ollama_base_url,
        transport=transport,
    )

    return TestClient(application)


def test_ollama_status_endpoint_returns_provider_status() -> None:
    """The API exposes normalized Ollama connectivity information."""

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"version": "0.13.0"})

    with create_client(httpx.MockTransport(handler)) as client:
        response = client.get(
            "/api/v1/providers/ollama",
            headers={"Authorization": f"Bearer {TEST_TOKEN}"},
        )

    assert response.status_code == 200
    assert response.json()["provider_id"] == "ollama"
    assert response.json()["status"] == "connected"
    assert response.json()["version"] == "0.13.0"


def test_ollama_models_endpoint_returns_installed_models() -> None:
    """The API returns the normalized installed model catalogue."""

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "models": [
                    {
                        "name": "qwen2.5:7b",
                        "model": "qwen2.5:7b",
                        "size": 5000000000,
                    }
                ]
            },
        )

    with create_client(httpx.MockTransport(handler)) as client:
        response = client.get(
            "/api/v1/providers/ollama/models",
            headers={"Authorization": f"Bearer {TEST_TOKEN}"},
        )

    assert response.status_code == 200
    assert response.json()["provider_id"] == "ollama"
    assert response.json()["models"][0]["name"] == "qwen2.5:7b"


def test_ollama_models_endpoint_returns_service_unavailable_on_failure() -> None:
    """The API reports provider failures without crashing Core."""

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(503)

    with create_client(httpx.MockTransport(handler)) as client:
        response = client.get(
            "/api/v1/providers/ollama/models",
            headers={"Authorization": f"Bearer {TEST_TOKEN}"},
        )

    assert response.status_code == 503
    assert "Ollama" in response.json()["detail"]


def test_provider_endpoints_require_runtime_authentication() -> None:
    """Provider APIs remain protected by existing runtime authentication."""

    with create_client(
        httpx.MockTransport(lambda request: httpx.Response(200, json={"version": "0.13.0"}))
    ) as client:
        response = client.get("/api/v1/providers/ollama")

    assert response.status_code == 401
