"""Inference provider API routes."""

from collections.abc import AsyncIterator
from typing import cast

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import StreamingResponse

from foundry_core.providers.contracts import (
    ChatCompletionRequest,
    ChatCompletionResponse,
    ModelListResponse,
    ModelProvider,
    ProviderStatus,
)
from foundry_core.providers.ollama import (
    ModelNotFoundError,
    ProviderInferenceError,
    ProviderTimeoutError,
    ProviderUnavailableError,
)

router = APIRouter(prefix="/providers", tags=["providers"])


def _get_ollama_provider(request: Request) -> ModelProvider:
    provider = getattr(request.app.state, "ollama_provider", None)

    if provider is None:
        raise HTTPException(
            status_code=503,
            detail="Ollama provider is not configured.",
        )

    return cast(ModelProvider, provider)


@router.get("/ollama", response_model=ProviderStatus)
async def get_ollama_status(request: Request) -> ProviderStatus:
    provider = _get_ollama_provider(request)
    return await provider.get_status()


@router.get("/ollama/models", response_model=ModelListResponse)
async def list_ollama_models(request: Request) -> ModelListResponse:
    provider = _get_ollama_provider(request)

    try:
        models = await provider.list_models()

        return ModelListResponse(
            provider_id="ollama",
            models=models,
        )

    except ProviderTimeoutError as error:
        raise HTTPException(status_code=504, detail=str(error)) from error
    except ProviderUnavailableError as error:
        raise HTTPException(status_code=503, detail=str(error)) from error
    except ProviderInferenceError as error:
        raise HTTPException(status_code=502, detail=str(error)) from error


@router.post(
    "/ollama/chat",
    response_model=ChatCompletionResponse,
)
async def chat_with_ollama(
    payload: ChatCompletionRequest,
    request: Request,
) -> ChatCompletionResponse:
    provider = _get_ollama_provider(request)

    try:
        return await provider.chat(payload)
    except ModelNotFoundError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except ProviderTimeoutError as error:
        raise HTTPException(status_code=504, detail=str(error)) from error
    except ProviderUnavailableError as error:
        raise HTTPException(status_code=503, detail=str(error)) from error
    except ProviderInferenceError as error:
        raise HTTPException(status_code=502, detail=str(error)) from error


@router.post("/ollama/chat/stream")
async def stream_ollama_chat(
    payload: ChatCompletionRequest,
    request: Request,
) -> StreamingResponse:
    provider = _get_ollama_provider(request)

    async def generate_events() -> AsyncIterator[str]:
        async for event in provider.stream_chat(payload):
            yield event.model_dump_json(exclude_none=True) + "\n"

    return StreamingResponse(
        generate_events(),
        media_type="application/x-ndjson",
        headers={
            "Cache-Control": "no-cache, no-transform",
            "X-Accel-Buffering": "no",
        },
    )
