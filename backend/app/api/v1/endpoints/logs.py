"""
Log ingestion endpoints — authenticated by API key (not JWT).
Clients send: Authorization: Bearer nxc_<key>
"""
import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException, Query, status
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.database import get_db
from app.core.dependencies import CurrentUser, require_service_access
from app.core.rate_limit import rate_limit
from app.core.security import hash_api_key
from app.models.models import LogEvent, LogLevel, Service
from app.schemas.schemas import (
    LogBatchIngestRequest,
    LogIngestRequest,
    LogIngestResponse,
    LogResponse,
)
from app.services.log_service import LogIngestionService

router = APIRouter()
_ingest_rate_limit = rate_limit("ingest", settings.RATE_LIMIT_INGEST_PER_MINUTE, 60)


async def _get_service_by_api_key(
    authorization: Annotated[str | None, Header()] = None,
    db: AsyncSession = Depends(get_db),
) -> Service:
    """Extract service from API key in Authorization header."""
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing or invalid Authorization header. Use: Bearer nxc_<api_key>",
        )
    raw_key = authorization.removeprefix("Bearer ").strip()
    if not raw_key.startswith("nxc_"):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid API key format",
        )
    key_hash = hash_api_key(raw_key)
    result = await db.execute(
        select(Service).where(Service.api_key_hash == key_hash, Service.is_active == True)
    )
    service = result.scalar_one_or_none()
    if service is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid API key",
        )
    return service


ApiKeyService = Annotated[Service, Depends(_get_service_by_api_key)]


@router.post(
    "/ingest",
    response_model=LogIngestResponse,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Ingest a single log event",
    description="Authenticated by service API key. Returns 202 immediately; processing is async.",
    dependencies=[Depends(_ingest_rate_limit)],
)
async def ingest_single(
    req: LogIngestRequest,
    service: ApiKeyService,
    db: AsyncSession = Depends(get_db),
):
    batch = LogBatchIngestRequest(logs=[req])
    return await LogIngestionService.ingest_batch(db, service, batch)


@router.post(
    "/ingest/batch",
    response_model=LogIngestResponse,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Ingest a batch of log events (up to 100)",
    dependencies=[Depends(_ingest_rate_limit)],
)
async def ingest_batch(
    req: LogBatchIngestRequest,
    service: ApiKeyService,
    db: AsyncSession = Depends(get_db),
):
    return await LogIngestionService.ingest_batch(db, service, req)


@router.get(
    "",
    response_model=list[LogResponse],
    summary="Query log events for a service (JWT authenticated)",
)
async def list_logs(
    current_user: CurrentUser,
    service_id: uuid.UUID = Query(..., description="Service UUID"),
    level: str | None = Query(None, pattern=r"^(debug|info|warning|error|critical)$"),
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    db: AsyncSession = Depends(get_db),
):
    """Read logs for a service. Enforces JWT authentication and organization membership."""
    await require_service_access(db, service_id, current_user)

    q = select(LogEvent).where(LogEvent.service_id == service_id)
    if level:
        q = q.where(LogEvent.level == LogLevel(level))
    q = q.order_by(desc(LogEvent.logged_at)).offset((page - 1) * page_size).limit(page_size)
    result = await db.execute(q)
    return list(result.scalars().all())
