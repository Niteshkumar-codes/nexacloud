"""
Health check endpoints.

GET /api/v1/health        — liveness probe (is the process alive?)
GET /api/v1/health/ready  — readiness probe (can it serve traffic?)

Kubernetes / Docker and load balancers use these two patterns.
In Phase 0, both return simple OK because we have no DB or Redis yet.
"""
import time
from datetime import datetime, timezone

from fastapi import APIRouter
from pydantic import BaseModel

from app.core.config import settings

router = APIRouter()

# Track server start time for uptime calculation
_START_TIME = time.time()


# ── Response Schemas ──────────────────────────────────────────────────────────

class HealthResponse(BaseModel):
    status: str
    version: str
    environment: str
    timestamp: str
    uptime_seconds: float


class ReadinessResponse(BaseModel):
    status: str
    checks: dict[str, str]


# ── Endpoints ─────────────────────────────────────────────────────────────────

@router.get(
    "/health",
    response_model=HealthResponse,
    summary="Liveness Probe",
    description="Returns 200 when the application process is alive.",
)
async def health_check() -> HealthResponse:
    return HealthResponse(
        status="healthy",
        version=settings.APP_VERSION,
        environment=settings.APP_ENV,
        timestamp=datetime.now(timezone.utc).isoformat(),
        uptime_seconds=round(time.time() - _START_TIME, 2),
    )


@router.get(
    "/health/ready",
    response_model=ReadinessResponse,
    summary="Readiness Probe",
    description=(
        "Returns 200 when the application is ready to serve traffic. "
        "In later phases this will check DB, Redis and other dependencies."
    ),
)
async def readiness_check() -> ReadinessResponse:
    # Phase 1+ will add real dependency checks (DB ping, Redis ping, etc.)
    checks = {
        "api": "ok",
        # "database": "pending",   # added in Phase 1
        # "redis":    "pending",   # added in Phase 3
    }
    return ReadinessResponse(status="ready", checks=checks)
