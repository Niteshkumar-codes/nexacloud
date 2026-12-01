"""
Log ingestion service — validates, normalises and stores log events.
Writes OutboxEvent rows atomically in the same DB transaction so Redis Streams
publishing is durable even if Redis is temporarily unavailable.
"""
import datetime as dt
import json
import logging
import uuid
from datetime import timezone

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.outbox import enqueue_log_outbox_event
from app.models.models import LogEvent, LogLevel, Service, ServiceStatus
from app.schemas.schemas import LogBatchIngestRequest, LogIngestResponse

logger = logging.getLogger(__name__)


class LogIngestionService:

    @staticmethod
    async def ingest_batch(
        db: AsyncSession,
        service: Service,
        req: LogBatchIngestRequest,
    ) -> LogIngestResponse:
        """
        Persist a batch of log events + outbox events atomically and update
        service last_seen_at. Fast-path Redis publishing happens post-commit.
        """
        ids: list[uuid.UUID] = []
        now = dt.datetime.now(timezone.utc)

        for log_req in req.logs:
            logged_at = log_req.timestamp
            if logged_at is None:
                logged_at = now
            elif logged_at.tzinfo is None:
                logged_at = logged_at.replace(tzinfo=timezone.utc)

            event_id = uuid.uuid4()
            metadata_json = json.dumps(log_req.metadata) if log_req.metadata else None
            event = LogEvent(
                id=event_id,
                service_id=service.id,
                level=LogLevel(log_req.level),
                message=log_req.message,
                source=log_req.source,
                trace_id=log_req.trace_id,
                metadata_json=metadata_json,
                logged_at=logged_at,
                processed=False,
            )
            db.add(event)
            enqueue_log_outbox_event(
                db,
                log_event_id=event_id,
                service_id=service.id,
                level=log_req.level,
                message=log_req.message,
                source=log_req.source,
                trace_id=log_req.trace_id,
                logged_at=logged_at,
                metadata_json=metadata_json,
            )
            ids.append(event_id)

        await db.flush()

        # Update service status to healthy on activity
        service.status = ServiceStatus.HEALTHY
        service.last_seen_at = now

        return LogIngestResponse(accepted=len(ids), ids=ids)
