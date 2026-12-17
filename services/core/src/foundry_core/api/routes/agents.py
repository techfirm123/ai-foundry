"""Agent definition management API routes."""

from typing import Annotated, NoReturn

from fastapi import APIRouter, HTTPException, Query, Request, status

from foundry_core.agents.commands import (
    AgentCreateRequest,
    AgentUpdateRequest,
    AgentVersionRequest,
)
from foundry_core.agents.contracts import (
    AgentDefinition,
    AgentDefinitionStatus,
)
from foundry_core.agents.repository import (
    AgentAlreadyExistsError,
    AgentNotFoundError,
    AgentRepositoryError,
    AgentVersionConflictError,
    ArchivedAgentError,
)
from foundry_core.agents.service import (
    AgentModelNotAvailableError,
    AgentProviderNotFoundError,
    AgentService,
    AgentStateConflictError,
)
from foundry_core.providers.ollama import (
    ProviderInferenceError,
    ProviderTimeoutError,
    ProviderUnavailableError,
)

router = APIRouter(prefix="/agents", tags=["agents"])


def _get_agent_service(request: Request) -> AgentService:
    """Resolve the application-scoped agent repository and providers."""

    repository = getattr(request.app.state, "agent_repository", None)
    providers = getattr(request.app.state, "agent_providers", None)

    if repository is None or providers is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Agent management is not initialized.",
        )

    return AgentService(
        repository=repository,
        providers=providers,
    )


def _raise_repository_error(error: Exception) -> NoReturn:
    """Translate repository and domain exceptions into HTTP errors."""

    if isinstance(error, AgentNotFoundError):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(error),
        ) from error

    if isinstance(
        error,
        (
            AgentAlreadyExistsError,
            AgentVersionConflictError,
            ArchivedAgentError,
            AgentStateConflictError,
        ),
    ):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(error),
        ) from error

    if isinstance(error, AgentRepositoryError):
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Agent storage operation failed.",
        ) from error

    raise error


@router.post(
    "",
    response_model=AgentDefinition,
    status_code=status.HTTP_201_CREATED,
)
def create_agent(
    payload: AgentCreateRequest,
    request: Request,
) -> AgentDefinition:
    """Create a new draft agent definition."""

    service = _get_agent_service(request)

    try:
        return service.create(payload)
    except (AgentAlreadyExistsError, AgentRepositoryError) as error:
        _raise_repository_error(error)


@router.get(
    "",
    response_model=list[AgentDefinition],
)
def list_agents(
    request: Request,
    agent_status: Annotated[
        AgentDefinitionStatus | None,
        Query(alias="status"),
    ] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 100,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> list[AgentDefinition]:
    """List agent definitions with optional status filtering."""

    service = _get_agent_service(request)

    try:
        return service.list(
            status=agent_status,
            limit=limit,
            offset=offset,
        )
    except AgentRepositoryError as error:
        _raise_repository_error(error)


@router.get(
    "/{agent_id}",
    response_model=AgentDefinition,
)
def get_agent(
    agent_id: str,
    request: Request,
) -> AgentDefinition:
    """Retrieve one agent definition."""

    service = _get_agent_service(request)

    try:
        return service.get(agent_id)
    except (AgentNotFoundError, AgentRepositoryError) as error:
        _raise_repository_error(error)


@router.put(
    "/{agent_id}",
    response_model=AgentDefinition,
)
def update_agent(
    agent_id: str,
    payload: AgentUpdateRequest,
    request: Request,
) -> AgentDefinition:
    """Update an agent definition with an expected-version check."""

    service = _get_agent_service(request)

    try:
        return service.update(agent_id, payload)
    except (
        AgentNotFoundError,
        AgentVersionConflictError,
        ArchivedAgentError,
        AgentRepositoryError,
    ) as error:
        _raise_repository_error(error)


@router.post(
    "/{agent_id}/activate",
    response_model=AgentDefinition,
)
async def activate_agent(
    agent_id: str,
    payload: AgentVersionRequest,
    request: Request,
) -> AgentDefinition:
    """Validate the configured model and activate a draft agent."""

    service = _get_agent_service(request)

    try:
        return await service.activate(
            agent_id,
            expected_version=payload.expected_version,
        )

    except (
        AgentNotFoundError,
        AgentVersionConflictError,
        ArchivedAgentError,
        AgentStateConflictError,
        AgentRepositoryError,
    ) as error:
        _raise_repository_error(error)

    except (
        AgentProviderNotFoundError,
        AgentModelNotAvailableError,
    ) as error:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(error),
        ) from error

    except ProviderTimeoutError as error:
        raise HTTPException(
            status_code=status.HTTP_504_GATEWAY_TIMEOUT,
            detail=str(error),
        ) from error

    except ProviderUnavailableError as error:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(error),
        ) from error

    except ProviderInferenceError as error:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=str(error),
        ) from error


@router.post(
    "/{agent_id}/archive",
    response_model=AgentDefinition,
)
def archive_agent(
    agent_id: str,
    payload: AgentVersionRequest,
    request: Request,
) -> AgentDefinition:
    """Archive an agent without deleting its definition."""

    service = _get_agent_service(request)

    try:
        return service.archive(
            agent_id,
            expected_version=payload.expected_version,
        )
    except (
        AgentNotFoundError,
        AgentVersionConflictError,
        ArchivedAgentError,
        AgentStateConflictError,
        AgentRepositoryError,
    ) as error:
        _raise_repository_error(error)
