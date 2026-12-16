"""Tests for the non-streaming inference API routes."""

import httpx
from fastapi.testclient import TestClient
from pydantic import SecretStr

from foundry_core.config.settings import Settings
from foundry_core.main import create_app
from foundry_core.providers.ollama import OllamaProvider

AUTH_HEADERS = {"Authorization": "Bearer test-runtime-token"}

CHAT_REQUEST = {
    "model": "llama3.2:latest",
    "messages": [{"role": "user", "content": "Explain dependency injection."}],
    "options": {
        "temperature": 0.4,
        "top_p": 0.85,
        "top_k": 30,
        "seed": 42,
        "num_predict": 256,
    },
}

CHAT_RESPONSE = {
    "model": "llama3.2:latest",
    "created_at": "2026-12-16T10:00:00Z",
    "message": {
        "role": "assistant",
        "content": "Dependency injection supplies dependencies to an object.",
    },
    "done": True,
    "done_reason": "stop",
    "total_duration": 1_500_000_000,
    "load_duration": 100_000_000,
    "prompt_eval_count": 25,
    "prompt_eval_duration": 200_000_000,
    "eval_count": 18,
    "eval_duration": 1_000_000_000,
}


def create_test_client(handler: httpx.MockTransport) -> TestClient:
    """Create an authenticated Core application with a mocked Ollama provider."""

    settings = Settings(
        environment="test",
        runtime_token=SecretStr("test-runtime-token"),
    )

    application = create_app(settings)
    application.state.ollama_provider = OllamaProvider(
        base_url="http://127.0.0.1:11434",
        transport=handler,
    )

    return TestClient(application)


def test_chat_route_returns_completion() -> None:
    """The route returns a normalized successful completion."""

    transport = httpx.MockTransport(lambda request: httpx.Response(200, json=CHAT_RESPONSE))

    with create_test_client(transport) as client:
        response = client.post(
            "/api/v1/providers/ollama/chat",
            json=CHAT_REQUEST,
            headers=AUTH_HEADERS,
        )

    assert response.status_code == 200

    payload = response.json()

    assert payload["model"] == "llama3.2:latest"
    assert payload["message"]["role"] == "assistant"
    assert "Dependency injection" in payload["message"]["content"]
    assert payload["done"] is True
    assert payload["eval_count"] == 18


def test_chat_route_returns_404_when_model_is_missing() -> None:
    """A missing Ollama model is returned as HTTP 404."""

    transport = httpx.MockTransport(
        lambda request: httpx.Response(
            404,
            json={"error": "model 'llama3.2:latest' not found"},
        )
    )

    with create_test_client(transport) as client:
        response = client.post(
            "/api/v1/providers/ollama/chat",
            json=CHAT_REQUEST,
            headers=AUTH_HEADERS,
        )

    assert response.status_code == 404
    assert "not found" in response.json()["detail"]


def test_chat_route_returns_503_when_provider_is_unavailable() -> None:
    """Provider server failures are returned as HTTP 503."""

    transport = httpx.MockTransport(
        lambda request: httpx.Response(500, json={"error": "internal error"})
    )

    with create_test_client(transport) as client:
        response = client.post(
            "/api/v1/providers/ollama/chat",
            json=CHAT_REQUEST,
            headers=AUTH_HEADERS,
        )

    assert response.status_code == 503


def test_chat_route_returns_504_when_inference_times_out() -> None:
    """Inference timeouts are returned as HTTP 504."""

    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("request timed out")

    transport = httpx.MockTransport(handler)

    with create_test_client(transport) as client:
        response = client.post(
            "/api/v1/providers/ollama/chat",
            json=CHAT_REQUEST,
            headers=AUTH_HEADERS,
        )

    assert response.status_code == 504
    assert "timeout" in response.json()["detail"].lower()


def test_chat_route_returns_502_for_invalid_provider_response() -> None:
    """Malformed provider responses are returned as HTTP 502."""

    transport = httpx.MockTransport(
        lambda request: httpx.Response(
            200,
            json={"model": "llama3.2:latest", "done": True},
        )
    )

    with create_test_client(transport) as client:
        response = client.post(
            "/api/v1/providers/ollama/chat",
            json=CHAT_REQUEST,
            headers=AUTH_HEADERS,
        )

    assert response.status_code == 502


def test_chat_route_requires_runtime_authentication() -> None:
    """The inference route remains protected by runtime authentication."""

    transport = httpx.MockTransport(lambda request: httpx.Response(200, json=CHAT_RESPONSE))

    with create_test_client(transport) as client:
        response = client.post(
            "/api/v1/providers/ollama/chat",
            json=CHAT_REQUEST,
        )

    assert response.status_code == 401


def test_chat_route_rejects_invalid_generation_options() -> None:
    """Invalid generation settings are rejected by request validation."""

    invalid_request = {
        **CHAT_REQUEST,
        "options": {
            "temperature": 5.0,
            "top_p": 0.85,
            "top_k": 30,
            "num_predict": 256,
        },
    }

    transport = httpx.MockTransport(lambda request: httpx.Response(200, json=CHAT_RESPONSE))

    with create_test_client(transport) as client:
        response = client.post(
            "/api/v1/providers/ollama/chat",
            json=invalid_request,
            headers=AUTH_HEADERS,
        )

    assert response.status_code == 422
