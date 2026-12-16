"""Tests for Ollama non-streaming inference."""

import httpx
import pytest

from foundry_core.providers.contracts import (
    ChatCompletionRequest,
    ChatMessage,
    GenerationOptions,
)
from foundry_core.providers.ollama import (
    ModelNotFoundError,
    OllamaProvider,
    ProviderInferenceError,
    ProviderTimeoutError,
    ProviderUnavailableError,
)


def create_request() -> ChatCompletionRequest:
    """Create a representative inference request."""

    return ChatCompletionRequest(
        model="llama3.2:latest",
        messages=[
            ChatMessage(role="system", content="You are a helpful assistant."),
            ChatMessage(role="user", content="Explain dependency injection."),
        ],
        options=GenerationOptions(
            temperature=0.4,
            top_p=0.85,
            top_k=30,
            seed=42,
            num_predict=256,
        ),
    )


def create_response() -> dict[str, object]:
    """Return a representative Ollama chat response."""

    return {
        "model": "llama3.2:latest",
        "created_at": "2026-12-16T10:00:00Z",
        "message": {
            "role": "assistant",
            "content": "Dependency injection supplies an object's dependencies.",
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


@pytest.mark.asyncio
async def test_chat_returns_normalized_completion() -> None:
    """A successful Ollama response is normalized."""

    transport = httpx.MockTransport(lambda request: httpx.Response(200, json=create_response()))
    provider = OllamaProvider(
        base_url="http://127.0.0.1:11434",
        transport=transport,
    )

    result = await provider.chat(create_request())

    assert result.model == "llama3.2:latest"
    assert result.message.role == "assistant"
    assert "Dependency injection" in result.message.content
    assert result.done is True
    assert result.prompt_eval_count == 25
    assert result.eval_count == 18
    assert result.done_reason == "stop"


@pytest.mark.asyncio
async def test_chat_sends_expected_ollama_payload() -> None:
    """The adapter maps provider-neutral options to Ollama's API."""

    captured: dict[str, object] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["method"] = request.method
        captured["path"] = request.url.path
        captured["payload"] = request.read().decode()
        return httpx.Response(200, json=create_response())

    provider = OllamaProvider(
        base_url="http://127.0.0.1:11434",
        transport=httpx.MockTransport(handler),
    )

    await provider.chat(create_request())

    assert captured["method"] == "POST"
    assert captured["path"] == "/api/chat"

    import json

    payload = json.loads(str(captured["payload"]))

    assert payload["model"] == "llama3.2:latest"
    assert payload["stream"] is False
    assert payload["messages"] == [
        {"role": "system", "content": "You are a helpful assistant."},
        {"role": "user", "content": "Explain dependency injection."},
    ]
    assert payload["options"] == {
        "temperature": 0.4,
        "top_p": 0.85,
        "top_k": 30,
        "seed": 42,
        "num_predict": 256,
    }


@pytest.mark.asyncio
async def test_chat_uses_default_generation_options() -> None:
    """Default generation options are supplied when omitted."""

    captured: dict[str, object] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        import json

        captured["payload"] = json.loads(request.read().decode())
        return httpx.Response(200, json=create_response())

    provider = OllamaProvider(
        base_url="http://127.0.0.1:11434",
        transport=httpx.MockTransport(handler),
    )

    request = ChatCompletionRequest(
        model="llama3.2:latest",
        messages=[ChatMessage(role="user", content="Hello")],
    )

    await provider.chat(request)

    payload = captured["payload"]
    assert isinstance(payload, dict)
    assert payload["options"] == {
        "temperature": 0.7,
        "top_p": 0.9,
        "top_k": 40,
        "num_predict": 512,
    }


@pytest.mark.asyncio
async def test_chat_raises_model_not_found_for_http_404() -> None:
    """A missing model is represented by a specific exception."""

    provider = OllamaProvider(
        base_url="http://127.0.0.1:11434",
        transport=httpx.MockTransport(
            lambda request: httpx.Response(
                404,
                json={"error": "model 'unknown-model' not found"},
            )
        ),
    )

    with pytest.raises(ModelNotFoundError, match="not found"):
        await provider.chat(create_request())


@pytest.mark.asyncio
async def test_chat_raises_timeout_error() -> None:
    """Inference timeouts are distinguishable from provider failures."""

    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("request timed out")

    provider = OllamaProvider(
        base_url="http://127.0.0.1:11434",
        transport=httpx.MockTransport(handler),
    )

    with pytest.raises(ProviderTimeoutError):
        await provider.chat(create_request())


@pytest.mark.asyncio
async def test_chat_raises_provider_unavailable_for_connection_error() -> None:
    """Connection failures are represented as provider-unavailable errors."""

    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection failed")

    provider = OllamaProvider(
        base_url="http://127.0.0.1:11434",
        transport=httpx.MockTransport(handler),
    )

    with pytest.raises(ProviderUnavailableError):
        await provider.chat(create_request())


@pytest.mark.asyncio
async def test_chat_raises_provider_unavailable_for_server_error() -> None:
    """Ollama server failures are represented consistently."""

    provider = OllamaProvider(
        base_url="http://127.0.0.1:11434",
        transport=httpx.MockTransport(
            lambda request: httpx.Response(500, json={"error": "internal error"})
        ),
    )

    with pytest.raises(ProviderUnavailableError):
        await provider.chat(create_request())


@pytest.mark.asyncio
async def test_chat_raises_inference_error_for_invalid_response_json() -> None:
    """Invalid JSON is rejected."""

    provider = OllamaProvider(
        base_url="http://127.0.0.1:11434",
        transport=httpx.MockTransport(lambda request: httpx.Response(200, content=b"not-json")),
    )

    with pytest.raises(ProviderInferenceError, match="invalid JSON"):
        await provider.chat(create_request())


@pytest.mark.asyncio
async def test_chat_raises_inference_error_for_incomplete_response() -> None:
    """An incomplete response is rejected for a non-streaming request."""

    payload = create_response()
    payload["done"] = False

    provider = OllamaProvider(
        base_url="http://127.0.0.1:11434",
        transport=httpx.MockTransport(lambda request: httpx.Response(200, json=payload)),
    )

    with pytest.raises(ProviderInferenceError, match="incomplete"):
        await provider.chat(create_request())


@pytest.mark.asyncio
async def test_chat_raises_inference_error_for_invalid_response_shape() -> None:
    """Unexpected response shapes are rejected."""

    provider = OllamaProvider(
        base_url="http://127.0.0.1:11434",
        transport=httpx.MockTransport(
            lambda request: httpx.Response(
                200,
                json={"model": "llama3.2:latest", "done": True},
            )
        ),
    )

    with pytest.raises(ProviderInferenceError, match="invalid inference response"):
        await provider.chat(create_request())


def test_generation_options_reject_invalid_values() -> None:
    """Generation settings enforce their supported ranges."""

    with pytest.raises(ValueError):
        GenerationOptions(temperature=3.0)

    with pytest.raises(ValueError):
        GenerationOptions(top_p=0.0)

    with pytest.raises(ValueError):
        GenerationOptions(top_k=1001)

    with pytest.raises(ValueError):
        GenerationOptions(num_predict=0)


def test_chat_request_requires_at_least_one_message() -> None:
    """An empty conversation is rejected."""

    with pytest.raises(ValueError):
        ChatCompletionRequest(
            model="llama3.2:latest",
            messages=[],
        )
