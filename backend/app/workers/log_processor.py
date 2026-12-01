"""
Redis Stream consumer worker for log event processing.

Architecture:
  - Consumer group: nexacloud-workers
  - Multiple worker instances can run concurrently
  - Messages are ACK'd only after successful DB commit
  - Pending messages older than CLAIM_IDLE_MS are reclaimed
  - After MAX_RETRIES failures the message is dead-lettered to
    nexacloud:logs:dead and ACK'd from the main stream

Usage:
  python -m app.workers.log_processor          # run with default worker id
  LOG_WORKER_ID=w2 python -m app.workers.log_processor
"""
import asyncio
import logging
import os
import signal
import time
import uuid
from typing import Optional

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.config import settings
from app.core.incident_classifier import build_fingerprint, classify_level
from app.core.outbox import relay_pending_outbox_events
from app.core.redis_client import close_redis_pool, get_redis_pool
from app.repositories.incident_repository import get_or_create_incident, mark_log_processed

logger = logging.getLogger(__name__)

# ── Stream config ──────────────────────────────────────────────────────────────
STREAM_KEY = "nexacloud:logs"
DEAD_LETTER_KEY = "nexacloud:logs:dead"
CONSUMER_GROUP = "nexacloud-workers"
BATCH_SIZE = 10          # messages read per XREADGROUP call
BLOCK_MS = 2000          # block wait if stream is empty
CLAIM_IDLE_MS = 30_000   # reclaim pending messages idle > 30 s
MAX_RETRIES = 3          # dead-letter after this many failures
OUTBOX_POLL_INTERVAL_S = 2.0


class LogStreamWorker:
    """Consumes log events from Redis Stream, relays outbox events, creates incidents."""

    def __init__(self, worker_id: str):
        self.worker_id = worker_id
        self._running = False
        self._last_outbox_poll = 0.0
        _engine_kwargs: dict = {"echo": False, "pool_pre_ping": True}
        if not settings.DATABASE_URL.startswith("sqlite"):
            _engine_kwargs.update({"pool_size": 3, "max_overflow": 5})
        self._db_engine = create_async_engine(settings.DATABASE_URL, **_engine_kwargs)
        self._session_factory = async_sessionmaker(
            bind=self._db_engine,
            class_=AsyncSession,
            expire_on_commit=False,
            autocommit=False,
            autoflush=False,
        )

    # ── Lifecycle ──────────────────────────────────────────────────────────────

    async def start(self) -> None:
        self._running = True
        await self._ensure_consumer_group()
        await self._relay_outbox_if_due(force=True)
        logger.info("Worker %s started — consuming from %s", self.worker_id, STREAM_KEY)
        await self._run_loop()

    async def stop(self) -> None:
        logger.info("Worker %s shutting down gracefully", self.worker_id)
        self._running = False

    async def _run_loop(self) -> None:
        while self._running:
            try:
                # 1. Relay any pending outbox events (e.g. if Redis was temporarily down)
                await self._relay_outbox_if_due()
                # 2. Reclaim abandoned pending messages from other workers
                await self._reclaim_pending()
                # 3. Read new messages
                await self._process_new_messages()
            except asyncio.CancelledError:
                self._running = False
                break
            except Exception as exc:
                logger.error("Worker %s loop error: %s", self.worker_id, exc, exc_info=True)
                await asyncio.sleep(5)

    async def _relay_outbox_if_due(self, force: bool = False) -> int:
        now = time.monotonic()
        if not force and (now - self._last_outbox_poll) < OUTBOX_POLL_INTERVAL_S:
            return 0
        self._last_outbox_poll = now
        try:
            count = await relay_pending_outbox_events(self._session_factory)
            if count:
                logger.info("Worker %s relayed %d pending outbox events", self.worker_id, count)
            return count
        except Exception as exc:
            logger.warning("Worker %s outbox relay error: %s", self.worker_id, exc)
            return 0

    # ── Consumer group setup ───────────────────────────────────────────────────

    async def _ensure_consumer_group(self) -> None:
        r = get_redis_pool()
        try:
            await r.xgroup_create(STREAM_KEY, CONSUMER_GROUP, id="0", mkstream=True)
            logger.info("Created consumer group %s", CONSUMER_GROUP)
        except Exception as exc:
            if "BUSYGROUP" in str(exc):
                logger.debug("Consumer group %s already exists", CONSUMER_GROUP)
            else:
                raise

    # ── New message processing ─────────────────────────────────────────────────

    async def _process_new_messages(self) -> None:
        r = get_redis_pool()
        results = await r.xreadgroup(
            groupname=CONSUMER_GROUP,
            consumername=self.worker_id,
            streams={STREAM_KEY: ">"},
            count=BATCH_SIZE,
            block=BLOCK_MS,
        )
        if not results:
            return

        for _stream_name, messages in results:
            for msg_id, fields in messages:
                await self._handle_message(msg_id, fields)

    # ── Pending message reclaim ────────────────────────────────────────────────

    async def _reclaim_pending(self) -> None:
        r = get_redis_pool()
        try:
            # XAUTOCLAIM reclaims messages idle > CLAIM_IDLE_MS from any consumer
            result = await r.xautoclaim(
                STREAM_KEY,
                CONSUMER_GROUP,
                self.worker_id,
                min_idle_time=CLAIM_IDLE_MS,
                start_id="0-0",
                count=BATCH_SIZE,
            )
            # result = (next_start_id, messages, deleted_ids)
            _, messages, _ = result
            for msg_id, fields in messages:
                logger.info("Reclaimed pending message: %s", msg_id)
                await self._handle_message(msg_id, fields, is_retry=True)
        except Exception as exc:
            logger.debug("XAUTOCLAIM skipped: %s", exc)

    # ── Core message handler ───────────────────────────────────────────────────

    async def _handle_message(
        self, msg_id: str, fields: dict, is_retry: bool = False
    ) -> None:
        r = get_redis_pool()
        log_event_id_str = fields.get("log_event_id", "")
        service_id_str = fields.get("service_id", "")

        try:
            log_event_id = uuid.UUID(log_event_id_str)
            service_id = uuid.UUID(service_id_str)
        except (ValueError, AttributeError):
            logger.warning("Malformed message %s — dead-lettering", msg_id)
            await self._dead_letter(msg_id, fields, reason="malformed_ids")
            return

        level = fields.get("level", "info")
        message = fields.get("message", "")
        source = fields.get("source") or None
        trace_id = fields.get("trace_id") or None

        try:
            await self._process_log_event(
                log_event_id=log_event_id,
                service_id=service_id,
                level=level,
                message=message,
                source=source,
                trace_id=trace_id,
            )
            # ACK only on success
            await r.xack(STREAM_KEY, CONSUMER_GROUP, msg_id)
            logger.debug("ACK'd message %s (log=%s)", msg_id, log_event_id)

        except Exception as exc:
            logger.error(
                "Failed to process message %s (log=%s): %s",
                msg_id, log_event_id, exc, exc_info=True,
            )
            # Check retry count — dead-letter if exhausted
            retry_count = await self._get_retry_count(msg_id)
            if retry_count >= MAX_RETRIES:
                await self._dead_letter(msg_id, fields, reason=str(exc))

    async def _process_log_event(
        self,
        *,
        log_event_id: uuid.UUID,
        service_id: uuid.UUID,
        level: str,
        message: str,
        source: Optional[str],
        trace_id: Optional[str],
    ) -> None:
        """
        Core processing logic executed within a database transaction.
        """
        severity, should_create_incident = classify_level(level)

        async with self._session_factory() as db:
            async with db.begin():
                # Mark log event as processed (idempotent — skip if already processed)
                should_process = await mark_log_processed(db, log_event_id)
                if not should_process:
                    logger.debug("Skipping already-processed log_event_id=%s", log_event_id)
                    return

                if should_create_incident:
                    fingerprint = build_fingerprint(service_id, message)
                    title = f"{level.upper()}: {message[:120]}"
                    incident, created = await get_or_create_incident(
                        db,
                        service_id=service_id,
                        fingerprint=fingerprint,
                        title=title,
                        severity=severity,
                    )
                    if created:
                        logger.info(
                            "Incident auto-detected: id=%s level=%s service=%s",
                            incident.id, level, service_id,
                        )

    async def _get_retry_count(self, msg_id: str) -> int:
        """Return how many times a pending message has been delivered."""
        r = get_redis_pool()
        try:
            pending = await r.xpending_range(STREAM_KEY, CONSUMER_GROUP, msg_id, msg_id, 1)
            if pending:
                return int(pending[0].get("times_delivered", 1))
        except Exception:
            pass
        return 0

    async def _dead_letter(self, msg_id: str, fields: dict, reason: str) -> None:
        """Move a permanently failing message to the dead-letter stream."""
        r = get_redis_pool()
        try:
            dead_fields = {**fields, "original_id": msg_id, "failure_reason": reason}
            await r.xadd(DEAD_LETTER_KEY, dead_fields)
            await r.xack(STREAM_KEY, CONSUMER_GROUP, msg_id)
            logger.warning(
                "Dead-lettered message %s: reason=%s", msg_id, reason
            )
        except Exception as exc:
            logger.error("Failed to dead-letter message %s: %s", msg_id, exc)

    async def close(self) -> None:
        await close_redis_pool()
        await self._db_engine.dispose()


# ── Entry point ───────────────────────────────────────────────────────────────

async def _main() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )
    worker_id = os.environ.get("LOG_WORKER_ID", f"worker-{uuid.uuid4().hex[:6]}")
    worker = LogStreamWorker(worker_id)

    # Graceful shutdown on SIGTERM/SIGINT
    loop = asyncio.get_running_loop()

    def _signal_handler():
        asyncio.ensure_future(worker.stop())

    for sig in (signal.SIGTERM, signal.SIGINT):
        try:
            loop.add_signal_handler(sig, _signal_handler)
        except NotImplementedError:
            # Windows doesn't support add_signal_handler for all signals
            pass

    try:
        await worker.start()
    finally:
        await worker.close()


if __name__ == "__main__":
    asyncio.run(_main())
