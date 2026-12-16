"""Ollama model provider adapter."""

import asyncio
import json
from collections.abc import AsyncIterator
from typing import Any

import httpx
from pydantic import BaseModel, ConfigDict, ValidationError

from foundry_core.providers.contracts import (
    ChatCompletionRequest,
    ChatCompletionResponse,
    ChatStreamEvent,
    ModelDetails,
    ModelInfo,
    ProviderStatus,
)

MAX_NDJSON_LINE_BYTES = 1024 * 1024
MAX_PROVIDER_ERROR_LENGTH = 500


class ProviderUnavailableError(RuntimeError):
    """Raised when the inference provider cannot be reached or is unhealthy."""


class ProviderTimeoutError(RuntimeError):
    """Raised when the provider request times out."""


class ModelNotFoundError(RuntimeError):
    """Raised when the requested model is not installed."""


class ProviderInferenceError(RuntimeError):
    """Raised when the provider cannot complete an inference request."""


class _OllamaStreamMessage(BaseModel):
    """Tolerant representation of an Ollama streamed message."""

    model_config = ConfigDict(extra="ignore")

    role: str | None = None
    content: str = ""
    thinking: str | None = None


class _OllamaStreamChunk(BaseModel):
    """Tolerant representation of one Ollama NDJSON chunk."""

    model_config = ConfigDict(extra="ignore")

    model: str
    message: _OllamaStreamMessage
    done: bool

    done_reason: str | None = None
    total_duration: int | None = None
    load_duration: int | None = None
    prompt_eval_count: int | None = None
    prompt_eval_duration: int | None = None
    eval_count: int | None = None
    eval_duration: int | None = None


class OllamaProvider:
    """Ollama adapter implementing discovery and chat inference."""

    def __init__(
        self,
        base_url: str,
        timeout_seconds: float = 3.0,
        inference_timeout_seconds: float = 300.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._timeout_seconds = timeout_seconds
        self._inference_timeout_seconds = inference_timeout_seconds
        self._transport = transport

    def _build_client(self, timeout_seconds: float) -> httpx.AsyncClient:
        return httpx.AsyncClient(
            base_url=self._base_url,
            timeout=httpx.Timeout(timeout_seconds),
            transport=self._transport,
            trust_env=False,
        )

    async def _get_json(self, endpoint: str) -> dict[str, Any]:
        """Fetch and validate a JSON object from Ollama."""

        try:
            async with self._build_client(self._timeout_seconds) as client:
                response = await client.get(endpoint)

            if response.status_code >= 500:
                raise ProviderUnavailableError(f"Ollama returned HTTP {response.status_code}.")

            if not response.is_success:
                raise ProviderInferenceError(f"Ollama returned HTTP {response.status_code}.")

            try:
                payload = json.loads(response.content)
            except (json.JSONDecodeError, UnicodeDecodeError) as error:
                raise ProviderInferenceError("Ollama returned invalid JSON.") from error

            if not isinstance(payload, dict):
                raise ProviderInferenceError("Ollama returned an invalid JSON response.")

            return payload

        except httpx.TimeoutException as error:
            raise ProviderTimeoutError("Ollama provider request timed out.") from error

        except httpx.HTTPError as error:
            raise ProviderUnavailableError("Unable to communicate with Ollama.") from error

    async def get_status(self) -> ProviderStatus:
        """Return Ollama connectivity information."""

        try:
            payload = await self._get_json("/api/version")
            version = payload.get("version")

            return ProviderStatus(
                provider_id="ollama",
                display_name="Ollama",
                status="connected",
                base_url=self._base_url,
                version=version if isinstance(version, str) else None,
                message="Ollama is available.",
            )

        except ProviderTimeoutError:
            return ProviderStatus(
                provider_id="ollama",
                display_name="Ollama",
                status="disconnected",
                base_url=self._base_url,
                version=None,
                message="Ollama did not respond before the connection timeout.",
            )

        except (ProviderUnavailableError, ProviderInferenceError):
            return ProviderStatus(
                provider_id="ollama",
                display_name="Ollama",
                status="disconnected",
                base_url=self._base_url,
                version=None,
                message="Ollama is unavailable or returned an invalid response.",
            )

    async def list_models(self) -> list[ModelInfo]:
        """Return the normalized installed model list."""

        payload = await self._get_json("/api/tags")
        raw_models = payload.get("models")

        if not isinstance(raw_models, list):
            raise ProviderUnavailableError("Ollama returned an invalid model catalogue.")

        models: list[ModelInfo] = []

        for item in raw_models:
            if not isinstance(item, dict):
                continue

            raw_details = item.get("details")
            details = None

            if isinstance(raw_details, dict):
                details = ModelDetails(
                    format=_optional_string(raw_details.get("format")),
                    family=_optional_string(raw_details.get("family")),
                    parameter_size=_optional_string(raw_details.get("parameter_size")),
                    quantization_level=_optional_string(raw_details.get("quantization_level")),
                )

            raw_name = item.get("name") or item.get("model")

            if not isinstance(raw_name, str) or not raw_name.strip():
                continue

            raw_size = item.get("size")
            size = raw_size if isinstance(raw_size, int) else None

            models.append(
                ModelInfo(
                    name=raw_name,
                    model=str(item.get("model") or raw_name),
                    size=size,
                    digest=_optional_string(item.get("digest")),
                    modified_at=_optional_string(item.get("modified_at")),
                    details=details,
                )
            )

        return models

    async def chat(
        self,
        request: ChatCompletionRequest,
    ) -> ChatCompletionResponse:
        """Execute a non-streaming chat completion."""

        payload = _build_chat_payload(request)
        payload["stream"] = False

        try:
            async with self._build_client(self._inference_timeout_seconds) as client:
                response = await client.post("/api/chat", json=payload)

            if response.status_code == 404:
                raise ModelNotFoundError(f"Model '{request.model}' was not found by Ollama.")

            if response.status_code >= 500:
                raise ProviderUnavailableError(_extract_error_message(response))

            if not response.is_success:
                raise ProviderInferenceError(_extract_error_message(response))

            try:
                response_payload = json.loads(response.content)
            except (json.JSONDecodeError, UnicodeDecodeError) as error:
                raise ProviderInferenceError("Ollama returned invalid JSON.") from error

            try:
                result = ChatCompletionResponse.model_validate(response_payload)
            except ValidationError as error:
                raise ProviderInferenceError(
                    "Ollama returned an invalid inference response."
                ) from error

            if not result.done:
                raise ProviderInferenceError("Ollama returned an incomplete inference response.")

            return result

        except httpx.TimeoutException as error:
            raise ProviderTimeoutError("Ollama inference request timeout.") from error

        except httpx.HTTPError as error:
            raise ProviderUnavailableError("Unable to communicate with Ollama.") from error

    async def stream_chat(
        self,
        request: ChatCompletionRequest,
    ) -> AsyncIterator[ChatStreamEvent]:
        """Stream normalized token and completion events from Ollama."""

        payload = _build_chat_payload(request)
        payload["stream"] = True

        visible_content_seen = False
        thinking_seen = False

        try:
            async with self._build_client(self._inference_timeout_seconds) as client:
                async with client.stream(
                    "POST",
                    "/api/chat",
                    json=payload,
                ) as response:
                    if not response.is_success:
                        body = await response.aread()

                        yield ChatStreamEvent(
                            event="error",
                            error=_extract_error_message_from_body(
                                response.status_code,
                                body,
                                request.model,
                            ),
                        )
                        return

                    async for line in _iter_ndjson_lines(response):
                        if not line.strip():
                            continue

                        try:
                            decoded_line = line.decode("utf-8")
                        except UnicodeDecodeError:
                            yield ChatStreamEvent(
                                event="error",
                                error="Ollama returned invalid UTF-8 in its streaming response.",
                            )
                            return

                        try:
                            raw_chunk = json.loads(decoded_line)
                        except json.JSONDecodeError:
                            yield ChatStreamEvent(
                                event="error",
                                error="Ollama returned invalid JSON in its streaming response.",
                            )
                            return

                        if not isinstance(raw_chunk, dict):
                            yield ChatStreamEvent(
                                event="error",
                                error="Ollama returned an invalid streaming response object.",
                            )
                            return

                        # Ollama can report an error in a streamed JSON
                        # object even when the HTTP response itself is 200.
                        raw_error = raw_chunk.get("error")

                        if isinstance(raw_error, str) and raw_error.strip():
                            yield ChatStreamEvent(
                                event="error",
                                error=raw_error[:MAX_PROVIDER_ERROR_LENGTH],
                            )
                            return

                        try:
                            chunk = _OllamaStreamChunk.model_validate(raw_chunk)
                        except ValidationError:
                            yield ChatStreamEvent(
                                event="error",
                                error="Ollama returned an invalid streaming response.",
                            )
                            return

                        if chunk.message.thinking:
                            thinking_seen = True

                        if chunk.message.content:
                            visible_content_seen = True

                            yield ChatStreamEvent(
                                event="token",
                                model=chunk.model,
                                content=chunk.message.content,
                            )

                        if chunk.done:
                            if not visible_content_seen:
                                if thinking_seen:
                                    error_message = (
                                        "Ollama generated internal reasoning "
                                        "but no user-facing answer. The request "
                                        "used its output budget without producing "
                                        "visible response text."
                                    )
                                else:
                                    error_message = (
                                        "Ollama completed without generating a user-facing answer."
                                    )

                                yield ChatStreamEvent(
                                    event="error",
                                    error=error_message,
                                )
                                return

                            yield ChatStreamEvent(
                                event="completed",
                                model=chunk.model,
                                done_reason=chunk.done_reason,
                                total_duration=chunk.total_duration,
                                load_duration=chunk.load_duration,
                                prompt_eval_count=chunk.prompt_eval_count,
                                prompt_eval_duration=chunk.prompt_eval_duration,
                                eval_count=chunk.eval_count,
                                eval_duration=chunk.eval_duration,
                            )
                            return

            yield ChatStreamEvent(
                event="error",
                error="Ollama stream ended before completion.",
            )

        except asyncio.CancelledError:
            # Preserve cancellation so the HTTP response and provider
            # connection are closed by their async context managers.
            raise

        except ProviderInferenceError as error:
            yield ChatStreamEvent(
                event="error",
                error=str(error),
            )

        except httpx.TimeoutException:
            yield ChatStreamEvent(
                event="error",
                error="Ollama streaming request timed out.",
            )

        except httpx.HTTPError:
            yield ChatStreamEvent(
                event="error",
                error="Ollama connection was interrupted during streaming.",
            )


async def _iter_ndjson_lines(
    response: httpx.Response,
    max_line_bytes: int = MAX_NDJSON_LINE_BYTES,
) -> AsyncIterator[bytes]:
    """Read bounded NDJSON lines from an HTTP response.

    Frames are assembled at the byte level so UTF-8 characters split
    between network chunks remain intact. The size limit is checked
    before a complete line is decoded or parsed.
    """

    if max_line_bytes < 1:
        raise ValueError("The NDJSON line size limit must be positive.")

    buffer = bytearray()

    async for chunk in response.aiter_bytes():
        offset = 0

        while offset < len(chunk):
            newline_index = chunk.find(b"\n", offset)

            if newline_index < 0:
                fragment = chunk[offset:]

                if len(buffer) + len(fragment) > max_line_bytes:
                    raise ProviderInferenceError(
                        "Ollama streaming event exceeded the maximum allowed size."
                    )

                buffer.extend(fragment)
                break

            fragment = chunk[offset:newline_index]

            if len(buffer) + len(fragment) > max_line_bytes:
                raise ProviderInferenceError(
                    "Ollama streaming event exceeded the maximum allowed size."
                )

            buffer.extend(fragment)

            line = bytes(buffer)
            buffer.clear()

            if line.endswith(b"\r"):
                line = line[:-1]

            yield line

            offset = newline_index + 1

    # Accept a final event that is not terminated by a newline.
    if buffer:
        line = bytes(buffer)

        if line.endswith(b"\r"):
            line = line[:-1]

        yield line


def _build_chat_payload(
    request: ChatCompletionRequest,
) -> dict[str, Any]:
    return {
        "model": request.model,
        "messages": [message.model_dump(mode="json") for message in request.messages],
        "options": request.options.model_dump(
            mode="json",
            exclude_none=True,
        ),
        "think": False,
    }


def _optional_string(value: object) -> str | None:
    return value if isinstance(value, str) else None


def _extract_error_message(response: httpx.Response) -> str:
    return _extract_error_message_from_body(
        response.status_code,
        response.content,
        "unknown",
    )


def _extract_error_message_from_body(
    status_code: int,
    body: bytes,
    model: str,
) -> str:
    try:
        payload = json.loads(body)
    except (json.JSONDecodeError, UnicodeDecodeError):
        payload = None

    if isinstance(payload, dict):
        detail = payload.get("error")

        if isinstance(detail, str) and detail.strip():
            return detail[:MAX_PROVIDER_ERROR_LENGTH]

    if status_code == 404:
        return f"Model '{model}' was not found by Ollama."

    if status_code >= 500:
        return "Ollama is currently unavailable."

    return f"Ollama rejected the inference request with HTTP {status_code}."
