"""
Transactional Outbox service for durable Redis Streams event delivery.

Guarantees:
1. OutboxEvent rows are written in the same PostgreSQL transaction as LogEvent rows.
2. Fast-path publishing runs ONLY after PostgreSQL commit succeeds.
3. If Redis is down or the API crashes before fast-path publishing, the worker's
   outbox relay recovers and publishes pending OutboxEvent rows with backoff.
"""
import json
import logging
import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.redis_client import get_redis_pool
from app.core.stream_publisher import STREAM_KEY, STREAM_MAXLEN
from app.models.models import OutboxEvent, OutboxStatus

logger = logging.getLogger(__name__)

MAX_OUTBOX_ATTEMPTS = 20


def enqueue_log_outbox_event(
    db: AsyncSession,
    *,
    log_event_id: uuid.UUID,
    service_id: uuid.UUID,
    level: str,
    message: str,
    source: str | None,
    trace_id: str | None,
    logged_at: datetime,
    metadata_json: str | None = None,
) -> OutboxEvent:
    """Create a PENDING OutboxEvent inside the caller's active DB transaction."""
    payload = {
        "log_event_id": str(log_event_id),
        "service_id": str(service_id),
        "level": level,
        "message": message,
        "source": source or "",
        "trace_id": trace_id or "",
        "logged_at": logged_at.isoformat(),
        "metadata_json": metadata_json or "",
    }
    outbox = OutboxEvent(
        id=uuid.uuid4(),
        aggregate_type="log_event",
        aggregate_id=log_event_id,
        stream_key=STREAM_KEY,
        payload_json=json.dumps(payload),
        status=OutboxStatus.PENDING,
        attempts=0,
        next_retry_at=datetime.now(timezone.utc),
    )
    db.add(outbox)
    db.info.setdefault("outbox_ids", []).append(outbox.id)
    return outbox


async def _publish_outbox_row(outbox: OutboxEvent) -> bool:
    """Publish a single OutboxEvent payload to Redis Stream. Updates row state."""
    now = datetime.now(timezone.utc)
    try:
        fields = json.loads(outbox.payload_json)
        r = get_redis_pool()
        await r.xadd(
            outbox.stream_key,
            fields,
            maxlen=STREAM_MAXLEN,
            approximate=True,
        )
        outbox.status = OutboxStatus.PUBLISHED
        outbox.published_at = now
        outbox.last_error = None
        return True
    except Exception as exc:
        outbox.attempts += 1
        outbox.last_error = f"{type(exc).__name__}: {exc}"[:500]
        if outbox.attempts >= MAX_OUTBOX_ATTEMPTS:
            outbox.status = OutboxStatus.FAILED
        else:
            backoff_seconds = min(300, 2 ** min(outbox.attempts, 8))
            outbox.next_retry_at = now + timedelta(seconds=backoff_seconds)
        logger.warning(
            "Outbox publish deferred (id=%s attempt=%d): %s",
            outbox.id,
            outbox.attempts,
            outbox.last_error,
        )
        return False


async def flush_outbox_by_ids(
    session_factory: async_sessionmaker[AsyncSession],
    outbox_ids: list[uuid.UUID],
) -> int:
    """
    Post-commit fast-path flush for newly committed OutboxEvent IDs.
    Never raises — any unpublished events remain PENDING for the worker relay.
    """
    if not outbox_ids:
        return 0
    published = 0
    try:
        async with session_factory() as db:
            async with db.begin():
                result = await db.execute(
                    select(OutboxEvent)
                    .where(
                        OutboxEvent.id.in_(outbox_ids),
                        OutboxEvent.status == OutboxStatus.PENDING,
                    )
                    .with_for_update(skip_locked=True)
                )
                rows = list(result.scalars().all())
                for row in rows:
                    if await _publish_outbox_row(row):
                        published += 1
    except Exception as exc:
        logger.warning("Post-commit outbox flush failed (will retry via relay): %s", exc)
    return published


async def relay_pending_outbox_events(
    session_factory: async_sessionmaker[AsyncSession],
    batch_size: int = 50,
) -> int:
    """
    Poll due PENDING outbox events and publish them to Redis Streams.
    Uses FOR UPDATE SKIP LOCKED so multiple workers can relay concurrently
    without double-publishing the same outbox row.
    """
    now = datetime.now(timezone.utc)
    published = 0
    async with session_factory() as db:
        async with db.begin():
            result = await db.execute(
                select(OutboxEvent)
                .where(
                    OutboxEvent.status == OutboxStatus.PENDING,
                    OutboxEvent.next_retry_at <= now,
                )
                .order_by(OutboxEvent.created_at.asc())
                .limit(batch_size)
                .with_for_update(skip_locked=True)
            )
            rows = list(result.scalars().all())
            for row in rows:
                if await _publish_outbox_row(row):
                    published += 1
    return published
