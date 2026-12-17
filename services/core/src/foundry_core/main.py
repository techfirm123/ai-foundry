"""FastAPI application composition."""

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from foundry_core import __version__
from foundry_core.agents.execution_repository import SQLiteAgentExecutionRepository
from foundry_core.agents.execution_service import AgentExecutionService
from foundry_core.agents.repository import SQLiteAgentRepository
from foundry_core.api.routes.agents import router as agents_router
from foundry_core.api.routes.executions import router as agent_executions_router
from foundry_core.api.routes.health import router as health_router
from foundry_core.api.routes.providers import router as providers_router
from foundry_core.api.security import RuntimeAuthenticationMiddleware
from foundry_core.config.settings import Settings, get_settings
from foundry_core.observability.logging import configure_logging
from foundry_core.providers.ollama import OllamaProvider
from foundry_core.storage.database import SQLiteDatabase

logger = logging.getLogger(__name__)


def create_app(settings: Settings | None = None) -> FastAPI:
    """Create and configure the Foundry Core application."""

    resolved_settings = settings if settings is not None else get_settings()

    configure_logging(resolved_settings.log_level)

    runtime_token = (
        resolved_settings.runtime_token.get_secret_value()
        if resolved_settings.runtime_token is not None
        else None
    )

    @asynccontextmanager
    async def lifespan(application: FastAPI) -> AsyncIterator[None]:
        """Initialize persistent services and manage application shutdown."""

        database = SQLiteDatabase(resolved_settings.data_dir / "foundry.sqlite3")

        agent_repository = SQLiteAgentRepository(database)
        agent_execution_repository = SQLiteAgentExecutionRepository(database)

        agent_providers = {
            "ollama": application.state.ollama_provider,
        }

        agent_execution_service = AgentExecutionService(
            agent_repository=agent_repository,
            execution_repository=agent_execution_repository,
            providers=agent_providers,
        )

        application.state.database = database
        application.state.agent_repository = agent_repository
        application.state.agent_execution_repository = agent_execution_repository
        application.state.agent_providers = agent_providers
        application.state.agent_execution_service = agent_execution_service

        logger.info(
            "Foundry Core started",
            extra={
                "event": "core.started",
                "environment": resolved_settings.environment,
                "database_schema_version": database.schema_version,
            },
        )

        try:
            yield
        finally:
            logger.info(
                "Foundry Core stopped",
                extra={"event": "core.stopped"},
            )

    application = FastAPI(
        title=resolved_settings.app_name,
        description="Local-first AI engineering runtime.",
        version=__version__,
        docs_url=("/docs" if resolved_settings.environment != "production" else None),
        openapi_url=("/openapi.json" if resolved_settings.environment != "production" else None),
        redoc_url=None,
        lifespan=lifespan,
    )

    application.state.ollama_provider = OllamaProvider(
        base_url=resolved_settings.ollama_base_url,
    )

    application.add_middleware(
        RuntimeAuthenticationMiddleware,
        token=runtime_token,
    )

    application.include_router(
        health_router,
        prefix="/api/v1",
    )

    application.include_router(
        providers_router,
        prefix="/api/v1",
    )

    application.include_router(
        agents_router,
        prefix="/api/v1",
    )

    application.include_router(
        agent_executions_router,
        prefix="/api/v1",
    )

    return application


app = create_app()
