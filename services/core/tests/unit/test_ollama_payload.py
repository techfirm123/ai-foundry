"""Tests for normalized Ollama request payloads."""

from foundry_core.providers.contracts import (
    ChatCompletionRequest,
    ChatMessage,
)
from foundry_core.providers.ollama import _build_chat_payload


def test_chat_payload_disables_thinking_by_default() -> None:
    request = ChatCompletionRequest(
        model="qwen3.5:9b",
        messages=[
            ChatMessage(
                role="user",
                content="Hello. Who are you?",
            )
        ],
    )

    payload = _build_chat_payload(request)

    assert payload["think"] is False
    assert "think" not in payload["options"]
