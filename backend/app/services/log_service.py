"""
Log ingestion service — validates, normalises and stores log events.
Also publishes to Redis Stream for async processing.
"""
import json
import logging
import uuid
from datetime import timezone

from fastapi import HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.stream_publisher import publish_log_event
from app.models.models import LogEvent, LogLevel, Service, ServiceStatus
from app.schemas.schemas import LogBatchIngestRequest, LogIngestRequest, LogIngestResponse

logger = logging.getLogger(__name__)


class LogIngestionService:

    @staticmethod
    async def ingest_batch(
        db: AsyncSession,
        service: Service,
        req: LogBatchIngestRequest,
    ) -> LogIngestResponse:
        """
        Persist a batch of log events and update service last_seen_at.
        After DB flush, publish each event to Redis Stream (best-effort).
        """
        ids: list[uuid.UUID] = []
        events_to_publish: list[dict] = []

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

            events_to_publish.append({
                "log_event_id": event_id,
                "service_id": service.id,
                "level": log_req.level,
                "message": log_req.message,
                "source": log_req.source,
                "trace_id": log_req.trace_id,
                "logged_at": event.logged_at,
                "metadata_json": event.metadata_json,
            })

        # Update service status to healthy on activity
        service.status = ServiceStatus.HEALTHY
        import datetime as dt
        service.last_seen_at = dt.datetime.now(timezone.utc)

        # Publish to Redis Stream (non-blocking, best-effort)
        # DB commit happens in the caller (get_db dependency)
        for ev in events_to_publish:
            try:
                await publish_log_event(**ev)
            except Exception as exc:
                logger.warning(
                    "Redis publish failed for log %s: %s — continuing",
                    ev["log_event_id"], exc,
                )

        return LogIngestResponse(accepted=len(ids), ids=ids)
