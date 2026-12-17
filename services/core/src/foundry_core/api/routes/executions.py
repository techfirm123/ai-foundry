"""Agent execution API routes."""

from collections.abc import AsyncIterator
from typing import Annotated, cast

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import StreamingResponse

from foundry_core.agents.contracts import (
    AgentDefinitionStatus,
    AgentExecution,
    AgentExecutionEvent,
    AgentRunRequest,
)
from foundry_core.agents.execution_repository import SQLiteAgentExecutionRepository
from foundry_core.agents.execution_service import AgentExecutionService
from foundry_core.agents.repository import SQLiteAgentRepository

router = APIRouter(prefix="/agents", tags=["agent-executions"])


def _get_agent_repository(request: Request) -> SQLiteAgentRepository:
    repository = getattr(request.app.state, "agent_repository", None)

    if repository is None:
        raise HTTPException(
            status_code=503,
            detail="Agent storage is not initialized.",
        )

    return cast(SQLiteAgentRepository, repository)


def _get_execution_repository(request: Request) -> SQLiteAgentExecutionRepository:
    repository = getattr(
        request.app.state,
        "agent_execution_repository",
        None,
    )

    if repository is None:
        raise HTTPException(
            status_code=503,
            detail="Agent execution storage is not initialized.",
        )

    return cast(SQLiteAgentExecutionRepository, repository)


def _get_execution_service(request: Request) -> AgentExecutionService:
    service = getattr(
        request.app.state,
        "agent_execution_service",
        None,
    )

    if service is None:
        raise HTTPException(
            status_code=503,
            detail="Agent execution service is not initialized.",
        )

    return cast(AgentExecutionService, service)


def _validate_execution_request(
    request: Request,
    agent_id: str,
    payload: AgentRunRequest,
) -> None:
    """Validate the execution request before starting the response stream."""

    if payload.agent_id != agent_id:
        raise HTTPException(
            status_code=422,
            detail="The agent_id in the request body must match the URL.",
        )

    agent_repository = _get_agent_repository(request)
    definition = agent_repository.get(agent_id)

    if definition is None:
        raise HTTPException(
            status_code=404,
            detail=f"Agent '{agent_id}' was not found.",
        )

    if definition.status != AgentDefinitionStatus.ACTIVE:
        raise HTTPException(
            status_code=409,
            detail=f"Agent '{agent_id}' must be active before execution.",
        )

    providers = getattr(request.app.state, "agent_providers", None)

    if providers is None or definition.model.provider_id not in providers:
        raise HTTPException(
            status_code=503,
            detail=(f"Provider '{definition.model.provider_id}' is not configured."),
        )

    _ = _get_execution_service(request)


@router.post(
    "/{agent_id}/executions",
    summary="Start an agent execution",
    response_description="A stream of persisted agent execution events.",
)
async def start_agent_execution(
    agent_id: str,
    payload: AgentRunRequest,
    request: Request,
) -> StreamingResponse:
    """Start an execution and stream its persisted events as NDJSON."""

    _validate_execution_request(request, agent_id, payload)
    service = _get_execution_service(request)

    async def generate_events() -> AsyncIterator[str]:
        async for event in service.execute(payload):
            yield event.model_dump_json(exclude_none=True) + "\n"

    return StreamingResponse(
        generate_events(),
        media_type="application/x-ndjson",
        headers={
            "Cache-Control": "no-cache, no-transform",
            "X-Accel-Buffering": "no",
        },
    )


@router.get(
    "/executions/{execution_id}",
    response_model=AgentExecution,
    summary="Get an agent execution",
)
async def get_agent_execution(
    execution_id: str,
    request: Request,
) -> AgentExecution:
    """Return the latest persisted state of an execution."""

    repository = _get_execution_repository(request)
    execution = repository.get(execution_id)

    if execution is None:
        raise HTTPException(
            status_code=404,
            detail=f"Execution '{execution_id}' was not found.",
        )

    return execution


@router.get(
    "/executions/{execution_id}/events",
    response_model=list[AgentExecutionEvent],
    response_model_exclude_none=True,
    summary="Replay agent execution events",
)
async def list_agent_execution_events(
    execution_id: str,
    request: Request,
    after_sequence: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
) -> list[AgentExecutionEvent]:
    """Return persisted events after the supplied sequence cursor."""

    repository = _get_execution_repository(request)
    execution = repository.get(execution_id)

    if execution is None:
        raise HTTPException(
            status_code=404,
            detail=f"Execution '{execution_id}' was not found.",
        )

    return repository.list_events(
        execution_id,
        after_sequence=after_sequence,
        limit=limit,
    )
