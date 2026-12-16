"""Tests for the Ollama provider adapter."""

import httpx
import pytest

from foundry_core.providers.ollama import (
    OllamaProvider,
    ProviderUnavailableError,
)


@pytest.mark.asyncio
async def test_status_returns_connected_provider() -> None:
    """A valid Ollama version response indicates connectivity."""

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/api/version"
        return httpx.Response(200, json={"version": "0.13.0"})

    provider = OllamaProvider(
        base_url="http://127.0.0.1:11434",
        transport=httpx.MockTransport(handler),
    )

    result = await provider.get_status()

    assert result.provider_id == "ollama"
    assert result.status == "connected"
    assert result.version == "0.13.0"


@pytest.mark.asyncio
async def test_status_returns_disconnected_when_service_is_unavailable() -> None:
    """Provider connectivity failure is represented as a normal status."""

    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("Connection refused", request=request)

    provider = OllamaProvider(
        base_url="http://127.0.0.1:11434",
        transport=httpx.MockTransport(handler),
    )

    result = await provider.get_status()

    assert result.status == "disconnected"
    assert result.version is None


@pytest.mark.asyncio
async def test_list_models_normalizes_ollama_response() -> None:
    """Ollama model metadata is normalized into provider-neutral contracts."""

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/api/tags"

        return httpx.Response(
            200,
            json={
                "models": [
                    {
                        "name": "llama3.2:latest",
                        "model": "llama3.2:latest",
                        "size": 2019393189,
                        "digest": "abc123",
                        "modified_at": "2026-12-01T10:00:00Z",
                        "details": {
                            "format": "gguf",
                            "family": "llama",
                            "parameter_size": "3.2B",
                            "quantization_level": "Q4_K_M",
                        },
                    }
                ]
            },
        )

    provider = OllamaProvider(
        base_url="http://127.0.0.1:11434",
        transport=httpx.MockTransport(handler),
    )

    models = await provider.list_models()

    assert len(models) == 1
    assert models[0].name == "llama3.2:latest"
    assert models[0].size == 2019393189
    assert models[0].details is not None
    assert models[0].details.family == "llama"
    assert models[0].details.parameter_size == "3.2B"


@pytest.mark.asyncio
async def test_list_models_returns_empty_list_when_no_models_are_installed() -> None:
    """An empty Ollama catalogue is a valid response."""

    provider = OllamaProvider(
        base_url="http://127.0.0.1:11434",
        transport=httpx.MockTransport(lambda request: httpx.Response(200, json={"models": []})),
    )

    assert await provider.list_models() == []


@pytest.mark.asyncio
async def test_list_models_rejects_invalid_catalogue() -> None:
    """Malformed model catalogue responses are rejected."""

    provider = OllamaProvider(
        base_url="http://127.0.0.1:11434",
        transport=httpx.MockTransport(lambda request: httpx.Response(200, json={"unexpected": []})),
    )

    with pytest.raises(ProviderUnavailableError):
        await provider.list_models()


@pytest.mark.asyncio
async def test_list_models_handles_http_errors() -> None:
    """Provider HTTP failures are normalized."""

    provider = OllamaProvider(
        base_url="http://127.0.0.1:11434",
        transport=httpx.MockTransport(lambda request: httpx.Response(500)),
    )

    with pytest.raises(ProviderUnavailableError):
        await provider.list_models()
