"""Hardening tests for Ollama streaming inference."""

import asyncio
from collections.abc import AsyncIterator

import httpx
import pytest

from foundry_core.providers.contracts import ChatCompletionRequest, ChatMessage
from foundry_core.providers.ollama import (
    OllamaProvider,
    ProviderInferenceError,
    _iter_ndjson_lines,
)


class ChunkedStream(httpx.AsyncByteStream):
    """An HTTP response stream that yields predefined network chunks."""

    def __init__(self, chunks: list[bytes]) -> None:
        self._chunks = chunks
        self.closed = False

    async def __aiter__(self) -> AsyncIterator[bytes]:
        for chunk in self._chunks:
            yield chunk

    async def aclose(self) -> None:
        self.closed = True


class BlockingStream(httpx.AsyncByteStream):
    """A stream that blocks after its first event until cancelled."""

    def __init__(self) -> None:
        self.started = asyncio.Event()
        self.release = asyncio.Event()
        self.closed = False

    async def __aiter__(self) -> AsyncIterator[bytes]:
        yield (
            b'{"model":"qwen3.5:9b",'
            b'"message":{"role":"assistant","content":"Hello"},'
            b'"done":false}\n'
        )

        self.started.set()
        await self.release.wait()

        yield (b'{"model":"qwen3.5:9b","message":{"role":"assistant","content":""},"done":true}\n')

    async def aclose(self) -> None:
        self.closed = True
        self.release.set()


class TimeoutAfterChunkStream(httpx.AsyncByteStream):
    """A stream that raises a read timeout after one valid event."""

    def __init__(self) -> None:
        self.closed = False

    async def __aiter__(self) -> AsyncIterator[bytes]:
        yield (
            b'{"model":"qwen3.5:9b",'
            b'"message":{"role":"assistant","content":"Partial"},'
            b'"done":false}\n'
        )

        raise httpx.ReadTimeout("Simulated read timeout")

    async def aclose(self) -> None:
        self.closed = True


def _request() -> ChatCompletionRequest:
    return ChatCompletionRequest(
        model="qwen3.5:9b",
        messages=[
            ChatMessage(
                role="user",
                content="Hello",
            )
        ],
    )


def _provider_for_stream(
    stream: httpx.AsyncByteStream,
    status_code: int = 200,
    response_body: bytes | None = None,
) -> OllamaProvider:
    def handler(request: httpx.Request) -> httpx.Response:
        if status_code == 200:
            return httpx.Response(
                status_code,
                headers={"content-type": "application/x-ndjson"},
                stream=stream,
                request=request,
            )

        return httpx.Response(
            status_code,
            content=response_body or b"",
            request=request,
        )

    return OllamaProvider(
        base_url="http://127.0.0.1:11434",
        transport=httpx.MockTransport(handler),
    )


async def _collect_events(
    provider: OllamaProvider,
) -> list:
    return [event async for event in provider.stream_chat(_request())]


@pytest.mark.asyncio
async def test_stream_handles_events_split_across_network_chunks() -> None:
    stream = ChunkedStream(
        [
            b'{"model":"qwen3.5:9b","message":{"role":"assistant","content":"Hello ',
            b"\xf0\x9f",
            b'\x8c\x8d"},"done":false}\r\n',
            b'{"model":"qwen3.5:9b","message":'
            b'{"role":"assistant","content":""},'
            b'"done":true,"eval_count":2,"eval_duration":100000000}\n',
        ]
    )

    events = await _collect_events(_provider_for_stream(stream))

    assert [event.event for event in events] == [
        "token",
        "completed",
    ]
    assert events[0].content == "Hello 🌍"
    assert events[1].eval_count == 2
    assert stream.closed


@pytest.mark.asyncio
async def test_stream_handles_multiple_events_in_one_network_chunk() -> None:
    stream = ChunkedStream(
        [
            b'{"model":"qwen3.5:9b","message":{"content":"A"},'
            b'"done":false}\n'
            b'{"model":"qwen3.5:9b","message":{"content":"B"},'
            b'"done":false}\n'
            b'{"model":"qwen3.5:9b","message":{"content":""},'
            b'"done":true}\n',
        ]
    )

    events = await _collect_events(_provider_for_stream(stream))

    assert [event.event for event in events] == [
        "token",
        "token",
        "completed",
    ]
    assert [event.content for event in events[:2]] == ["A", "B"]


@pytest.mark.asyncio
async def test_stream_accepts_final_event_without_newline() -> None:
    stream = ChunkedStream(
        [
            b'{"model":"qwen3.5:9b","message":{"content":"Answer"},'
            b'"done":false}\n'
            b'{"model":"qwen3.5:9b","message":{"content":""},'
            b'"done":true}',
        ]
    )

    events = await _collect_events(_provider_for_stream(stream))

    assert [event.event for event in events] == [
        "token",
        "completed",
    ]


@pytest.mark.asyncio
async def test_stream_returns_error_for_malformed_json() -> None:
    stream = ChunkedStream([b"this-is-not-json\n"])

    events = await _collect_events(_provider_for_stream(stream))

    assert len(events) == 1
    assert events[0].event == "error"
    assert "invalid JSON" in (events[0].error or "")


@pytest.mark.asyncio
async def test_stream_returns_error_for_invalid_utf8() -> None:
    stream = ChunkedStream(
        [
            b'{"model":"qwen3.5:9b","message":{"content":"\xff"},"done":false}\n',
        ]
    )

    events = await _collect_events(_provider_for_stream(stream))

    assert len(events) == 1
    assert events[0].event == "error"
    assert "UTF-8" in (events[0].error or "")


@pytest.mark.asyncio
async def test_stream_returns_provider_error_payload() -> None:
    stream = ChunkedStream(
        [
            b'{"error":"model is currently overloaded"}\n',
        ]
    )

    events = await _collect_events(_provider_for_stream(stream))

    assert len(events) == 1
    assert events[0].event == "error"
    assert events[0].error == "model is currently overloaded"


@pytest.mark.asyncio
async def test_stream_reports_incomplete_response() -> None:
    stream = ChunkedStream(
        [
            b'{"model":"qwen3.5:9b","message":{"content":"Partial"},"done":false}\n',
        ]
    )

    events = await _collect_events(_provider_for_stream(stream))

    assert [event.event for event in events] == [
        "token",
        "error",
    ]
    assert "ended before completion" in (events[-1].error or "")


@pytest.mark.asyncio
async def test_stream_reports_completion_without_visible_answer() -> None:
    stream = ChunkedStream(
        [
            b'{"model":"qwen3.5:9b","message":{"content":""},"done":true}\n',
        ]
    )

    events = await _collect_events(_provider_for_stream(stream))

    assert len(events) == 1
    assert events[0].event == "error"
    assert "user-facing answer" in (events[0].error or "")


@pytest.mark.asyncio
async def test_stream_reports_thinking_without_visible_answer() -> None:
    stream = ChunkedStream(
        [
            b'{"model":"qwen3.5:9b","message":'
            b'{"thinking":"Internal reasoning","content":""},'
            b'"done":true}\n',
        ]
    )

    events = await _collect_events(_provider_for_stream(stream))

    assert len(events) == 1
    assert events[0].event == "error"
    assert "internal reasoning" in (events[0].error or "")


@pytest.mark.asyncio
async def test_stream_preserves_partial_output_before_read_timeout() -> None:
    stream = TimeoutAfterChunkStream()

    events = await _collect_events(_provider_for_stream(stream))

    assert [event.event for event in events] == [
        "token",
        "error",
    ]
    assert events[0].content == "Partial"
    assert "timed out" in (events[-1].error or "")
    assert stream.closed


@pytest.mark.asyncio
async def test_stream_propagates_cancellation_and_closes_response() -> None:
    stream = BlockingStream()
    provider = _provider_for_stream(stream)
    iterator = provider.stream_chat(_request())

    first_event = await anext(iterator)

    assert first_event.event == "token"
    assert first_event.content == "Hello"

    pending_event = asyncio.create_task(anext(iterator))

    await asyncio.wait_for(stream.started.wait(), timeout=2)

    pending_event.cancel()

    with pytest.raises(asyncio.CancelledError):
        await pending_event

    assert stream.closed


@pytest.mark.asyncio
async def test_stream_sends_think_false_to_ollama() -> None:
    received_payload: dict = {}

    stream = ChunkedStream(
        [
            b'{"model":"qwen3.5:9b","message":{"content":"Answer"},'
            b'"done":false}\n'
            b'{"model":"qwen3.5:9b","message":{"content":""},'
            b'"done":true}\n',
        ]
    )

    def handler(request: httpx.Request) -> httpx.Response:
        import json

        received_payload.update(json.loads(request.content))

        return httpx.Response(
            200,
            headers={"content-type": "application/x-ndjson"},
            stream=stream,
            request=request,
        )

    provider = OllamaProvider(
        base_url="http://127.0.0.1:11434",
        transport=httpx.MockTransport(handler),
    )

    events = await _collect_events(provider)

    assert received_payload["think"] is False
    assert received_payload["stream"] is True
    assert events[-1].event == "completed"


@pytest.mark.asyncio
async def test_ndjson_reader_rejects_oversized_event() -> None:
    response = httpx.Response(
        200,
        stream=ChunkedStream([b"x" * 17 + b"\n"]),
    )

    with pytest.raises(
        ProviderInferenceError,
        match="exceeded the maximum allowed size",
    ):
        async for _ in _iter_ndjson_lines(response, max_line_bytes=16):
            pass

    await response.aclose()


@pytest.mark.asyncio
async def test_ndjson_reader_rejects_oversized_fragmented_event() -> None:
    response = httpx.Response(
        200,
        stream=ChunkedStream(
            [
                b"x" * 10,
                b"y" * 7,
            ]
        ),
    )

    with pytest.raises(
        ProviderInferenceError,
        match="exceeded the maximum allowed size",
    ):
        async for _ in _iter_ndjson_lines(response, max_line_bytes=16):
            pass

    await response.aclose()


@pytest.mark.asyncio
async def test_ndjson_reader_accepts_event_at_exact_size_limit() -> None:
    response = httpx.Response(
        200,
        stream=ChunkedStream([b"12345678\n"]),
    )

    lines = [line async for line in _iter_ndjson_lines(response, max_line_bytes=8)]

    assert lines == [b"12345678"]
    await response.aclose()


@pytest.mark.asyncio
async def test_ndjson_reader_rejects_non_positive_limit() -> None:
    response = httpx.Response(
        200,
        stream=ChunkedStream([]),
    )

    with pytest.raises(ValueError, match="must be positive"):
        async for _ in _iter_ndjson_lines(response, max_line_bytes=0):
            pass

    await response.aclose()
