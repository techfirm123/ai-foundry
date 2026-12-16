"""Provider-neutral contracts for model discovery and inference."""

from collections.abc import AsyncIterator
from typing import Literal, Protocol

from pydantic import BaseModel, ConfigDict, Field


class ProviderStatus(BaseModel):
    """Connectivity information for an inference provider."""

    provider_id: str
    display_name: str
    status: str
    base_url: str
    version: str | None = None
    message: str


class ModelDetails(BaseModel):
    """Normalized model metadata."""

    format: str | None = None
    family: str | None = None
    parameter_size: str | None = None
    quantization_level: str | None = None


class ModelInfo(BaseModel):
    """Provider-neutral installed model representation."""

    name: str
    model: str
    size: int | None = None
    digest: str | None = None
    modified_at: str | None = None
    details: ModelDetails | None = None


class ModelListResponse(BaseModel):
    """Installed models returned by the provider API."""

    provider_id: str
    models: list[ModelInfo]


class ChatMessage(BaseModel):
    """Strict incoming chat message."""

    model_config = ConfigDict(extra="forbid")

    role: Literal["system", "user", "assistant"]
    content: str = Field(min_length=1, max_length=100_000)


class ChatResponseMessage(BaseModel):
    """Normalized assistant message returned by an inference provider."""

    model_config = ConfigDict(extra="ignore")

    role: Literal["assistant"]
    content: str = Field(default="", max_length=500_000)


class GenerationOptions(BaseModel):
    """Generation parameters shared across inference providers."""

    model_config = ConfigDict(extra="forbid")

    temperature: float = Field(default=0.7, ge=0.0, le=2.0)
    top_p: float = Field(default=0.9, gt=0.0, le=1.0)
    top_k: int = Field(default=40, ge=0, le=1000)
    seed: int | None = Field(default=None, ge=0)
    num_predict: int = Field(default=512, ge=1, le=32768)


class ChatCompletionRequest(BaseModel):
    """Provider-neutral chat completion request."""

    model_config = ConfigDict(extra="forbid")

    model: str = Field(min_length=1, max_length=256)
    messages: list[ChatMessage] = Field(min_length=1, max_length=1000)
    options: GenerationOptions = Field(default_factory=GenerationOptions)


class ChatCompletionResponse(BaseModel):
    """Normalized non-streaming chat completion response."""

    model_config = ConfigDict(extra="ignore")

    model: str
    created_at: str
    message: ChatResponseMessage
    done: bool
    done_reason: str | None = None

    total_duration: int | None = None
    load_duration: int | None = None
    prompt_eval_count: int | None = None
    prompt_eval_duration: int | None = None
    eval_count: int | None = None
    eval_duration: int | None = None


class ChatStreamEvent(BaseModel):
    """Provider-neutral event emitted during streaming inference."""

    model_config = ConfigDict(extra="forbid")

    event: Literal["token", "completed", "error"]
    content: str | None = None
    model: str | None = None
    done_reason: str | None = None

    total_duration: int | None = None
    load_duration: int | None = None
    prompt_eval_count: int | None = None
    prompt_eval_duration: int | None = None
    eval_count: int | None = None
    eval_duration: int | None = None

    error: str | None = None


class ModelProvider(Protocol):
    """Contract implemented by model inference providers."""

    async def get_status(self) -> ProviderStatus:
        """Return provider connectivity information."""
        ...

    async def list_models(self) -> list[ModelInfo]:
        """Return the provider's normalized installed models."""
        ...

    async def chat(
        self,
        request: ChatCompletionRequest,
    ) -> ChatCompletionResponse:
        """Execute a non-streaming chat completion."""
        ...

    def stream_chat(
        self,
        request: ChatCompletionRequest,
    ) -> AsyncIterator[ChatStreamEvent]:
        """Stream a chat completion as normalized events."""
        ...
