"""
Incident management endpoints — CRUD and AI root-cause analysis.
"""
import uuid

from fastapi import APIRouter, Depends, Query
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.dependencies import CurrentUser
from app.models.models import AuditEvent, Incident, IncidentStatus
from app.schemas.schemas import IncidentResponse, IncidentUpdateRequest

router = APIRouter()


@router.get(
    "",
    response_model=list[IncidentResponse],
    summary="List incidents for a service",
)
async def list_incidents(
    service_id: uuid.UUID = Query(...),
    status_filter: str | None = Query(None, alias="status"),
    severity: str | None = Query(None),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    current_user: CurrentUser = None,
    db: AsyncSession = Depends(get_db),
):
    q = select(Incident).where(Incident.service_id == service_id)
    if status_filter:
        q = q.where(Incident.status == IncidentStatus(status_filter))
    if severity:
        from app.models.models import IncidentSeverity
        q = q.where(Incident.severity == IncidentSeverity(severity))
    q = q.order_by(desc(Incident.detected_at)).offset((page - 1) * page_size).limit(page_size)
    result = await db.execute(q)
    return list(result.scalars().all())


@router.get(
    "/{incident_id}",
    response_model=IncidentResponse,
    summary="Get incident details",
)
async def get_incident(
    incident_id: uuid.UUID,
    current_user: CurrentUser = None,
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(select(Incident).where(Incident.id == incident_id))
    incident = result.scalar_one_or_none()
    if incident is None:
        from fastapi import HTTPException
        raise HTTPException(status_code=404, detail="Incident not found")
    return incident


@router.patch(
    "/{incident_id}",
    response_model=IncidentResponse,
    summary="Update incident status or assignment",
)
async def update_incident(
    incident_id: uuid.UUID,
    req: IncidentUpdateRequest,
    current_user: CurrentUser = None,
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(select(Incident).where(Incident.id == incident_id))
    incident = result.scalar_one_or_none()
    if incident is None:
        from fastapi import HTTPException
        raise HTTPException(status_code=404, detail="Incident not found")

    import datetime as dt
    now = dt.datetime.now(dt.timezone.utc)

    if req.status is not None:
        old_status = incident.status
        incident.status = IncidentStatus(req.status)
        if req.status == "acknowledged" and incident.acknowledged_at is None:
            incident.acknowledged_at = now
        elif req.status == "resolved" and incident.resolved_at is None:
            incident.resolved_at = now

        # Audit
        db.add(AuditEvent(
            incident_id=incident.id,
            actor_id=current_user.id if current_user else None,
            action="status_changed",
            detail=f"{old_status.value} → {req.status}",
        ))

    if req.severity is not None:
        from app.models.models import IncidentSeverity
        incident.severity = IncidentSeverity(req.severity)

    if req.assigned_to_id is not None:
        incident.assigned_to_id = req.assigned_to_id
        db.add(AuditEvent(
            incident_id=incident.id,
            actor_id=current_user.id if current_user else None,
            action="assigned",
            detail=str(req.assigned_to_id),
        ))

    if req.description is not None:
        incident.description = req.description

    incident.updated_at = now
    return incident
