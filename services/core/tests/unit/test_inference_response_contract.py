"""Tests for provider-specific inference response normalization."""

from foundry_core.providers.contracts import ChatCompletionResponse


def test_accepts_provider_specific_thinking_metadata() -> None:
    payload = {
        "model": "qwen3.5:9b",
        "created_at": "2026-12-16T10:00:00Z",
        "message": {
            "role": "assistant",
            "content": "AI Foundry local inference is working.",
            "thinking": "Additional provider-specific metadata.",
        },
        "done": True,
        "done_reason": "stop",
        "total_duration": 1_200_000_000,
        "load_duration": 100_000_000,
        "prompt_eval_count": 15,
        "prompt_eval_duration": 200_000_000,
        "eval_count": 12,
        "eval_duration": 900_000_000,
    }

    result = ChatCompletionResponse.model_validate(payload)

    assert result.model == "qwen3.5:9b"
    assert result.message.role == "assistant"
    assert result.message.content == "AI Foundry local inference is working."
    assert result.done is True


def test_ignores_additional_provider_response_fields() -> None:
    payload = {
        "model": "test-model",
        "created_at": "2026-12-16T10:00:00Z",
        "message": {
            "role": "assistant",
            "content": "Hello",
            "thinking": "Internal provider metadata",
            "tool_calls": [],
        },
        "done": True,
        "provider_metadata": {
            "custom_field": "custom value",
        },
    }

    result = ChatCompletionResponse.model_validate(payload)

    assert result.message.content == "Hello"
    assert not hasattr(result.message, "thinking")


def test_rejects_invalid_assistant_role() -> None:
    payload = {
        "model": "test-model",
        "created_at": "2026-12-16T10:00:00Z",
        "message": {
            "role": "user",
            "content": "Unexpected role",
        },
        "done": True,
    }

    try:
        ChatCompletionResponse.model_validate(payload)
    except ValueError:
        pass
    else:
        raise AssertionError("An invalid assistant role should be rejected.")
