"""
Log ingestion service — validates, normalises and stores log events.
Also publishes to Redis Stream for async processing.
"""
import json
import uuid
from datetime import timezone

from fastapi import HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.models import LogEvent, LogLevel, Service, ServiceStatus
from app.schemas.schemas import LogBatchIngestRequest, LogIngestRequest, LogIngestResponse


class LogIngestionService:

    @staticmethod
    async def ingest_batch(
        db: AsyncSession,
        service: Service,
        req: LogBatchIngestRequest,
    ) -> LogIngestResponse:
        """
        Persist a batch of log events and update service last_seen_at.
        Redis publishing is handled separately by the event publisher.
        """
        ids: list[uuid.UUID] = []

        for log_req in req.logs:
            logged_at = log_req.timestamp
            if logged_at is not None and logged_at.tzinfo is None:
                # Assume UTC if no timezone
                logged_at = logged_at.replace(tzinfo=timezone.utc)

            event_id = uuid.uuid4()
            event = LogEvent(
                id=event_id,
                service_id=service.id,
                level=LogLevel(log_req.level),
                message=log_req.message,
                source=log_req.source,
                trace_id=log_req.trace_id,
                metadata_json=json.dumps(log_req.metadata) if log_req.metadata else None,
                logged_at=logged_at,
                processed=False,
            )
            db.add(event)
            await db.flush()  # populate event.id from DB
            ids.append(event_id)

        # Update service status to healthy on activity
        service.status = ServiceStatus.HEALTHY
        import datetime as dt
        service.last_seen_at = dt.datetime.now(timezone.utc)

        return LogIngestResponse(accepted=len(ids), ids=ids)
