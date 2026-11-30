"""
Redis connection management.

A single async Redis pool is shared across the application.
If Redis is unavailable, log ingestion falls back to DB-only mode.
"""
import logging
from typing import Optional

import redis.asyncio as aioredis

from app.core.config import settings

logger = logging.getLogger(__name__)

_pool: Optional[aioredis.Redis] = None


def get_redis_pool() -> aioredis.Redis:
    """Return the shared Redis connection pool (created lazily)."""
    global _pool
    if _pool is None:
        _pool = aioredis.from_url(
            settings.REDIS_URL,
            encoding="utf-8",
            decode_responses=True,
            socket_connect_timeout=2,
            socket_timeout=2,
            retry_on_timeout=True,
        )
    return _pool


async def close_redis_pool() -> None:
    global _pool
    if _pool is not None:
        await _pool.aclose()
        _pool = None


async def ping_redis() -> bool:
    """Return True if Redis is reachable, False otherwise."""
    try:
        r = get_redis_pool()
        return await r.ping()
    except Exception as exc:
        logger.warning("Redis ping failed: %s", exc)
        return False
