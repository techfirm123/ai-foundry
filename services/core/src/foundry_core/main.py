"""Application entry point for Foundry Core."""

from fastapi import FastAPI

from foundry_core.api.routes.health import router as health_router


def create_app() -> FastAPI:
    """Create and configure the Foundry Core API application."""

    application = FastAPI(
        title="AI Foundry Core",
        description="Local-first AI engineering runtime.",
        version="0.1.0",
        docs_url="/docs",
        redoc_url=None,
    )

    application.include_router(
        health_router,
        prefix="/api/v1",
    )

    return application


app = create_app()