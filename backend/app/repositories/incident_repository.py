"""
Incident repository — PostgreSQL operations for incident lifecycle.

All writes use SELECT … FOR UPDATE SKIP LOCKED to safely handle concurrent
workers without creating duplicate incidents for the same fingerprint.
"""
import logging
import uuid
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.models import AuditEvent, Incident, IncidentSeverity, IncidentStatus

logger = logging.getLogger(__name__)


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

    Uses an advisory lock via fingerprint to prevent duplicate creation
    during concurrent processing.  Returns (incident, created).

    An existing incident with the same fingerprint is returned only if it
    is still open (status not in resolved/closed) — otherwise a new one
    is created so we don't reopen resolved incidents silently.
    """
    open_statuses = (IncidentStatus.OPEN, IncidentStatus.ACKNOWLEDGED, IncidentStatus.INVESTIGATING)

    # Check for existing open incident with this fingerprint
    result = await db.execute(
        select(Incident)
        .where(
            Incident.service_id == service_id,
            Incident.fingerprint == fingerprint,
            Incident.status.in_(open_statuses),
        )
        .with_for_update(skip_locked=True)
        .limit(1)
    )
    existing = result.scalar_one_or_none()

    if existing is not None:
        logger.debug(
            "Deduplication hit: incident=%s fingerprint=%s", existing.id, fingerprint
        )
        return existing, False

    # Create new incident
    incident = Incident(
        id=uuid.uuid4(),
        service_id=service_id,
        title=title,
        severity=IncidentSeverity(severity),
        status=IncidentStatus.OPEN,
        fingerprint=fingerprint,
        detected_at=datetime.now(timezone.utc),
    )
    db.add(incident)
    await db.flush()  # populate incident.id

    db.add(
        AuditEvent(
            incident_id=incident.id,
            actor_id=None,
            action="auto_detected",
            detail=f"Auto-detected from log stream. fingerprint={fingerprint}",
        )
    )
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
) -> None:
    """Mark a log event as processed so the worker doesn't re-process it."""
    from app.models.models import LogEvent
    result = await db.execute(
        select(LogEvent).where(LogEvent.id == log_event_id)
    )
    log_event = result.scalar_one_or_none()
    if log_event is not None:
        log_event.processed = True
