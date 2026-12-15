"""Health endpoint."""

from typing import Literal

from fastapi import APIRouter
from pydantic import BaseModel

from foundry_core import __version__

router = APIRouter()


class HealthResponse(BaseModel):
    """Core health response contract."""

    status: Literal["ok"] = "ok"
    service: str = "foundry-core"
    version: str = __version__


@router.get(
    "/health",
    response_model=HealthResponse,
    summary="Check Core health",
    tags=["system"],
)
async def get_health() -> HealthResponse:
    """Return the Core service health status."""

    return HealthResponse()
