"""
Redis connection management.

A single async Redis pool is shared across the application.
If Redis is unavailable, log ingestion falls back to DB-only mode.
"""
import logging
import time
from typing import Optional

import redis.asyncio as aioredis

from app.core.config import settings

logger = logging.getLogger(__name__)

_pool: Optional[aioredis.Redis] = None
_redis_down_until: float = 0.0
_CIRCUIT_COOLDOWN_S = 10.0


def is_redis_circuit_open() -> bool:
    """True when Redis recently failed so non-critical callers can fall back immediately."""
    return time.monotonic() < _redis_down_until


def mark_redis_down() -> None:
    global _redis_down_until
    _redis_down_until = time.monotonic() + _CIRCUIT_COOLDOWN_S


def mark_redis_up() -> None:
    global _redis_down_until
    _redis_down_until = 0.0


def get_redis_pool() -> aioredis.Redis:
    """Return the shared Redis connection pool (created lazily)."""
    global _pool
    if _pool is None:
        _pool = aioredis.from_url(
            settings.REDIS_URL,
            encoding="utf-8",
            decode_responses=True,
            socket_connect_timeout=0.5,
            socket_timeout=1.0,
            retry_on_timeout=False,
        )
    return _pool


async def close_redis_pool() -> None:
    global _pool
    if _pool is not None:
        await _pool.aclose()
        _pool = None
    mark_redis_up()


async def ping_redis() -> bool:
    """Return True if Redis is reachable, False otherwise."""
    try:
        r = get_redis_pool()
        ok = bool(await r.ping())
        if ok:
            mark_redis_up()
        return ok
    except Exception as exc:
        mark_redis_down()
        logger.warning("Redis ping failed: %s", exc)
        return False
