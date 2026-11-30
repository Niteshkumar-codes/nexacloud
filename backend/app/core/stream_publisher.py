"""
Redis Streams event publisher.

After log events are persisted to PostgreSQL, the ingestion endpoint
calls publish_log_event() to put the event onto the Redis Stream
'nexacloud:logs' for async worker consumption.

Design decisions:
- MAXLEN ~100_000 to bound memory; older messages are trimmed approximately.
- If Redis is unavailable the publish is a no-op — PostgreSQL is the source
  of truth and the worker can back-fill unprocessed events on startup.
- Each stream entry carries all data needed by the worker so it doesn't
  need to re-query the DB on the hot path.
"""
import json
import logging
import uuid
from datetime import datetime

from app.core.redis_client import get_redis_pool

logger = logging.getLogger(__name__)

STREAM_KEY = "nexacloud:logs"
STREAM_MAXLEN = 100_000


async def publish_log_event(
    *,
    log_event_id: uuid.UUID,
    service_id: uuid.UUID,
    level: str,
    message: str,
    source: str | None,
    trace_id: str | None,
    logged_at: datetime,
    metadata_json: str | None = None,
) -> bool:
    """
    Publish a log event to the Redis Stream.

    Returns True on success, False if Redis is unavailable.
    Never raises — log ingestion must not fail because of Redis.
    """
    try:
        r = get_redis_pool()
        fields = {
            "log_event_id": str(log_event_id),
            "service_id": str(service_id),
            "level": level,
            "message": message,
            "source": source or "",
            "trace_id": trace_id or "",
            "logged_at": logged_at.isoformat(),
            "metadata_json": metadata_json or "",
        }
        await r.xadd(STREAM_KEY, fields, maxlen=STREAM_MAXLEN, approximate=True)
        return True
    except Exception as exc:
        logger.warning(
            "Redis publish skipped (Redis unavailable): log_event_id=%s error=%s",
            log_event_id,
            exc,
        )
        return False


async def publish_log_batch(events: list[dict]) -> int:
    """Publish multiple log events; returns count successfully published."""
    published = 0
    for ev in events:
        ok = await publish_log_event(**ev)
        if ok:
            published += 1
    return published
