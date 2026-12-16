"""Tests for Ollama streaming inference."""

import httpx
import pytest

from foundry_core.providers.contracts import (
    ChatCompletionRequest,
    ChatMessage,
)
from foundry_core.providers.ollama import OllamaProvider


def create_request() -> ChatCompletionRequest:
    return ChatCompletionRequest(
        model="qwen3.5:9b",
        messages=[
            ChatMessage(
                role="user",
                content="Explain Rust ownership.",
            )
        ],
    )


def create_provider(response: httpx.Response) -> OllamaProvider:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.method == "POST"
        assert request.url.path == "/api/chat"
        return response

    return OllamaProvider(
        base_url="http://127.0.0.1:11434",
        transport=httpx.MockTransport(handler),
    )


@pytest.mark.asyncio
async def test_streams_token_events_and_completion_metadata() -> None:
    body = (
        b"\n".join(
            [
                (
                    b'{"model":"qwen3.5:9b","message":{"role":"assistant",'
                    b'"content":"Rust uses "},"done":false}'
                ),
                (
                    b'{"model":"qwen3.5:9b","message":{"role":"assistant",'
                    b'"content":"ownership."},"done":false}'
                ),
                (
                    b'{"model":"qwen3.5:9b","message":{"role":"assistant",'
                    b'"content":""},"done_reason":"stop","done":true,'
                    b'"total_duration":1200000000,"load_duration":100000000,'
                    b'"prompt_eval_count":15,"prompt_eval_duration":200000000,'
                    b'"eval_count":12,"eval_duration":900000000}'
                ),
            ]
        )
        + b"\n"
    )

    provider = create_provider(
        httpx.Response(
            200,
            content=body,
            headers={"content-type": "application/x-ndjson"},
        )
    )

    events = [event async for event in provider.stream_chat(create_request())]

    assert [event.event for event in events] == [
        "token",
        "token",
        "completed",
    ]

    assert [event.content for event in events[:2]] == [
        "Rust uses ",
        "ownership.",
    ]

    completion = events[-1]

    assert completion.model == "qwen3.5:9b"
    assert completion.done_reason == "stop"
    assert completion.prompt_eval_count == 15
    assert completion.eval_count == 12
    assert completion.total_duration == 1_200_000_000


@pytest.mark.asyncio
async def test_ignores_provider_specific_thinking_metadata() -> None:
    body = (
        b'{"model":"qwen3.5:9b","message":{"role":"assistant",'
        b'"thinking":"Provider-specific reasoning metadata",'
        b'"content":"The answer is 42."},"done":false}\n'
        b'{"model":"qwen3.5:9b","message":{"role":"assistant",'
        b'"content":""},"done":true}\n'
    )

    provider = create_provider(httpx.Response(200, content=body))

    events = [event async for event in provider.stream_chat(create_request())]

    assert events[0].event == "token"
    assert events[0].content == "The answer is 42."
    assert events[-1].event == "completed"


@pytest.mark.asyncio
async def test_emits_error_event_when_model_is_missing() -> None:
    provider = create_provider(
        httpx.Response(
            404,
            json={"error": "model not found"},
        )
    )

    events = [event async for event in provider.stream_chat(create_request())]

    assert len(events) == 1
    assert events[0].event == "error"
    assert "model not found" in (events[0].error or "")


@pytest.mark.asyncio
async def test_emits_error_event_for_invalid_stream_chunk() -> None:
    provider = create_provider(
        httpx.Response(
            200,
            content=b'{"model":"qwen3.5:9b","message":{},"done":"invalid"}\n',
        )
    )

    events = [event async for event in provider.stream_chat(create_request())]

    assert len(events) == 1
    assert events[0].event == "error"
    assert events[0].error == "Ollama returned an invalid streaming response."


@pytest.mark.asyncio
async def test_emits_error_when_stream_ends_without_completion() -> None:
    provider = create_provider(
        httpx.Response(
            200,
            content=(
                b'{"model":"qwen3.5:9b","message":{"role":"assistant",'
                b'"content":"Partial answer"},"done":false}\n'
            ),
        )
    )

    events = [event async for event in provider.stream_chat(create_request())]

    assert len(events) == 2
    assert events[0].event == "token"
    assert events[0].content == "Partial answer"
    assert events[1].event == "error"
    assert events[1].error == "Ollama stream ended before completion."


@pytest.mark.asyncio
async def test_emits_error_when_provider_times_out() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("simulated timeout")

    provider = OllamaProvider(
        base_url="http://127.0.0.1:11434",
        transport=httpx.MockTransport(handler),
    )

    events = [event async for event in provider.stream_chat(create_request())]

    assert len(events) == 1
    assert events[0].event == "error"
    assert events[0].error == "Ollama streaming request timed out."


@pytest.mark.asyncio
async def test_emits_error_when_provider_connection_fails() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("simulated connection failure")

    provider = OllamaProvider(
        base_url="http://127.0.0.1:11434",
        transport=httpx.MockTransport(handler),
    )

    events = [event async for event in provider.stream_chat(create_request())]

    assert len(events) == 1
    assert events[0].event == "error"
    assert events[0].error == ("Ollama connection was interrupted during streaming.")
