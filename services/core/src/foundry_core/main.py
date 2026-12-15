"""FastAPI application composition."""

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from foundry_core import __version__
from foundry_core.api.routes.health import router as health_router
from foundry_core.config.settings import Settings, get_settings
from foundry_core.observability.logging import configure_logging

logger = logging.getLogger(__name__)


def create_app(settings: Settings | None = None) -> FastAPI:
    """Create and configure the Foundry Core application."""

    resolved_settings = settings if settings is not None else get_settings()

    configure_logging(resolved_settings.log_level)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        """Manage application startup and shutdown."""

        logger.info(
            "Foundry Core started",
            extra={
                "event": "core.started",
                "environment": resolved_settings.environment,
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
        docs_url="/docs",
        redoc_url=None,
        lifespan=lifespan,
    )

    application.include_router(
        health_router,
        prefix="/api/v1",
    )

    return application


app = create_app()
