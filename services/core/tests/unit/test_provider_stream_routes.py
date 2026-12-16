"""Tests for the provider streaming API route."""

import json

import httpx
from fastapi import FastAPI
from fastapi.testclient import TestClient

from foundry_core.api.routes.providers import router
from foundry_core.providers.ollama import OllamaProvider


def test_stream_route_returns_normalized_ndjson_events() -> None:
    body = (
        b'{"model":"qwen3.5:9b","message":{"role":"assistant",'
        b'"content":"Hello"},"done":false}\n'
        b'{"model":"qwen3.5:9b","message":{"role":"assistant",'
        b'"content":""},"done_reason":"stop","done":true,'
        b'"eval_count":1,"eval_duration":100000000}\n'
    )

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.method == "POST"
        assert request.url.path == "/api/chat"

        payload = json.loads(request.content)
        assert payload["stream"] is True
        assert payload["model"] == "qwen3.5:9b"

        return httpx.Response(
            200,
            content=body,
            headers={"content-type": "application/x-ndjson"},
        )

    provider = OllamaProvider(
        base_url="http://127.0.0.1:11434",
        transport=httpx.MockTransport(handler),
    )

    app = FastAPI()
    app.include_router(router, prefix="/api/v1")
    app.state.ollama_provider = provider

    with TestClient(app) as client:
        response = client.post(
            "/api/v1/providers/ollama/chat/stream",
            json={
                "model": "qwen3.5:9b",
                "messages": [
                    {
                        "role": "user",
                        "content": "Say hello.",
                    }
                ],
            },
        )

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("application/x-ndjson")

    events = [json.loads(line) for line in response.text.splitlines() if line.strip()]

    assert [event["event"] for event in events] == [
        "token",
        "completed",
    ]

    assert events[0]["content"] == "Hello"
    assert events[1]["done_reason"] == "stop"
    assert events[1]["eval_count"] == 1
