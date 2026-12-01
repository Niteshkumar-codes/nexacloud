"""
Incident repository — PostgreSQL operations for incident lifecycle.

Concurrency & deduplication:
- Uses PostgreSQL transaction-scoped advisory locks + partial unique index on
  (service_id, fingerprint) for open statuses so concurrent workers never
  create duplicate incidents for the same error pattern.
"""
import hashlib
import logging
import uuid
from datetime import datetime, timezone

from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.models import (
    AuditEvent,
    Incident,
    IncidentSeverity,
    IncidentStatus,
    LogEvent,
)

logger = logging.getLogger(__name__)

_OPEN_STATUSES = (
    IncidentStatus.OPEN,
    IncidentStatus.ACKNOWLEDGED,
    IncidentStatus.INVESTIGATING,
)


def _advisory_lock_key(service_id: uuid.UUID, fingerprint: str) -> int:
    digest = hashlib.sha256(f"{service_id}:{fingerprint}".encode()).digest()
    return int.from_bytes(digest[:8], byteorder="big", signed=True)


async def get_or_create_incident(
    db: AsyncSession,
    *,
    service_id: uuid.UUID,
    fingerprint: str,
    title: str,
    severity: str,
) -> tuple[Incident, bool]:
    """
    Idempotently create or return an existing open incident.

    Acquires a transaction-scoped advisory lock on PostgreSQL and relies on
    the partial unique index `uq_open_incident_fingerprint` as a safety net.
    Returns (incident, created).
    """
    bind = db.get_bind()
    if bind is not None and bind.dialect.name == "postgresql":
        lock_key = _advisory_lock_key(service_id, fingerprint)
        await db.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": lock_key})

    query = (
        select(Incident)
        .where(
            Incident.service_id == service_id,
            Incident.fingerprint == fingerprint,
            Incident.status.in_(_OPEN_STATUSES),
        )
        .limit(1)
    )
    if bind is not None and bind.dialect.name == "postgresql":
        query = query.with_for_update()

    result = await db.execute(query)
    existing = result.scalar_one_or_none()

    if existing is not None:
        logger.debug(
            "Deduplication hit: incident=%s fingerprint=%s", existing.id, fingerprint
        )
        return existing, False

    incident = Incident(
        id=uuid.uuid4(),
        service_id=service_id,
        title=title,
        severity=IncidentSeverity(severity),
        status=IncidentStatus.OPEN,
        fingerprint=fingerprint,
        detected_at=datetime.now(timezone.utc),
    )
    try:
        async with db.begin_nested():
            db.add(incident)
            await db.flush()
            db.add(
                AuditEvent(
                    incident_id=incident.id,
                    actor_id=None,
                    action="auto_detected",
                    detail=f"Auto-detected from log stream. fingerprint={fingerprint}",
                )
            )
            await db.flush()
    except IntegrityError:
        result = await db.execute(
            select(Incident)
            .where(
                Incident.service_id == service_id,
                Incident.fingerprint == fingerprint,
                Incident.status.in_(_OPEN_STATUSES),
            )
            .limit(1)
        )
        existing = result.scalar_one()
        return existing, False

    logger.info(
        "New incident created: id=%s service=%s severity=%s fingerprint=%s",
        incident.id,
        service_id,
        severity,
        fingerprint,
    )
    return incident, True


async def mark_log_processed(
    db: AsyncSession, log_event_id: uuid.UUID
) -> bool:
    """
    Mark a log event as processed.
    Returns False if the log event was already processed (idempotency guard),
    True otherwise.
    """
    query = select(LogEvent).where(LogEvent.id == log_event_id)
    bind = db.get_bind()
    if bind is not None and bind.dialect.name == "postgresql":
        query = query.with_for_update()

    result = await db.execute(query)
    log_event = result.scalar_one_or_none()
    if log_event is not None:
        if log_event.processed:
            return False
        log_event.processed = True
    return True
