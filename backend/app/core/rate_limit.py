"""
Rate limiting dependency using Redis (when available) with in-memory fallback.
"""
import asyncio
import time
from collections import defaultdict, deque

from fastapi import HTTPException, Request, status

from app.core.config import settings
from app.core.redis_client import (
    get_redis_pool,
    is_redis_circuit_open,
    mark_redis_down,
    mark_redis_up,
)

_memory_buckets: dict[str, deque[float]] = defaultdict(deque)
_memory_lock = asyncio.Lock()


def reset_in_memory_rate_limits() -> None:
    """Clear in-memory rate limit state (primarily for tests)."""
    _memory_buckets.clear()


async def _check_redis_limit(key: str, max_requests: int, window_seconds: int) -> bool | None:
    """Return True if allowed, False if limited, or None if Redis is unavailable."""
    if is_redis_circuit_open():
        return None
    try:
        r = get_redis_pool()
        count = await r.incr(key)
        if count == 1:
            await r.expire(key, window_seconds)
        mark_redis_up()
        return count <= max_requests
    except Exception:
        mark_redis_down()
        return None


async def _check_memory_limit(key: str, max_requests: int, window_seconds: int) -> bool:
    now = time.monotonic()
    cutoff = now - window_seconds
    async with _memory_lock:
        bucket = _memory_buckets[key]
        while bucket and bucket[0] <= cutoff:
            bucket.popleft()
        if len(bucket) >= max_requests:
            return False
        bucket.append(now)
        return True


def rate_limit(scope: str, max_requests: int, window_seconds: int = 60):
    """FastAPI dependency enforcing a per-IP request rate limit."""
    async def _dependency(request: Request) -> None:
        if not settings.RATE_LIMIT_ENABLED:
            return
        client_ip = request.client.host if request.client else "unknown"
        key = f"rl:{scope}:{client_ip}"

        allowed = await _check_redis_limit(key, max_requests, window_seconds)
        if allowed is None:
            allowed = await _check_memory_limit(key, max_requests, window_seconds)

        if not allowed:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Rate limit exceeded. Please retry later.",
                headers={"Retry-After": str(window_seconds)},
            )

    return _dependency
