"""
Async SQLAlchemy 2.x engine and session factory.
All database interactions use the AsyncSession from here.
"""
from collections.abc import AsyncGenerator

from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import DeclarativeBase

from app.core.config import settings


# ── Engine ────────────────────────────────────────────────────────────────────
_engine_kwargs: dict = {
    "echo": settings.DEBUG,
    "pool_pre_ping": True,  # detect stale connections
}
if not settings.DATABASE_URL.startswith("sqlite"):
    _engine_kwargs.update({"pool_size": 10, "max_overflow": 20})

engine = create_async_engine(settings.DATABASE_URL, **_engine_kwargs)

# ── Session factory ───────────────────────────────────────────────────────────
AsyncSessionLocal = async_sessionmaker(
    bind=engine,
    class_=AsyncSession,
    expire_on_commit=False,
    autocommit=False,
    autoflush=False,
)


# ── Base class for all ORM models ─────────────────────────────────────────────
class Base(DeclarativeBase):
    pass


# ── FastAPI dependency ────────────────────────────────────────────────────────
async def get_db() -> AsyncGenerator[AsyncSession, None]:
    """Yield an async database session, roll back on error, flush outbox post-commit."""
    async with AsyncSessionLocal() as session:
        try:
            yield session
            outbox_ids = list(session.info.pop("outbox_ids", []))
            await session.commit()
        except Exception:
            session.info.pop("outbox_ids", None)
            await session.rollback()
            raise

    if outbox_ids:
        from app.core.outbox import flush_outbox_by_ids

        await flush_outbox_by_ids(AsyncSessionLocal, outbox_ids)
