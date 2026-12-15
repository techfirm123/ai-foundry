"""Health endpoint."""

from typing import Literal

from fastapi import APIRouter
from pydantic import BaseModel

router = APIRouter()


class HealthResponse(BaseModel):
    """Health status response."""

    status: Literal["ok"] = "ok"
    service: str = "foundry-core"
    version: str = "0.1.0"


@router.get("/health", response_model=HealthResponse, tags=["system"])
async def get_health() -> HealthResponse:
    """Return the current Core API health status."""

    return HealthResponse()