"""
Incident management endpoints — CRUD and lifecycle updates with org isolation & RBAC.
"""
import datetime as dt
import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.dependencies import (
    CurrentUser,
    require_incident_access,
    require_service_access,
)
from app.models.models import (
    AuditEvent,
    Incident,
    IncidentSeverity,
    IncidentStatus,
    OrganizationMember,
    OrgRole,
)
from app.schemas.schemas import IncidentResponse, IncidentUpdateRequest

router = APIRouter()

_WRITE_ROLES = (OrgRole.OWNER, OrgRole.ADMIN, OrgRole.MEMBER)


@router.get(
    "",
    response_model=list[IncidentResponse],
    summary="List incidents for a service",
)
async def list_incidents(
    current_user: CurrentUser,
    service_id: uuid.UUID = Query(...),
    status_filter: str | None = Query(
        None,
        alias="status",
        pattern=r"^(open|acknowledged|investigating|resolved|closed)$",
    ),
    severity: str | None = Query(
        None,
        pattern=r"^(critical|high|medium|low)$",
    ),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
):
    await require_service_access(db, service_id, current_user)

    q = select(Incident).where(Incident.service_id == service_id)
    if status_filter:
        q = q.where(Incident.status == IncidentStatus(status_filter))
    if severity:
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
    current_user: CurrentUser,
    db: AsyncSession = Depends(get_db),
):
    incident, _ = await require_incident_access(db, incident_id, current_user)
    return incident


@router.patch(
    "/{incident_id}",
    response_model=IncidentResponse,
    summary="Update incident status or assignment",
)
async def update_incident(
    incident_id: uuid.UUID,
    req: IncidentUpdateRequest,
    current_user: CurrentUser,
    db: AsyncSession = Depends(get_db),
):
    incident, membership = await require_incident_access(
        db, incident_id, current_user, allowed_roles=_WRITE_ROLES
    )

    now = dt.datetime.now(dt.timezone.utc)

    if req.status is not None:
        old_status = incident.status
        incident.status = IncidentStatus(req.status)
        if req.status == "acknowledged" and incident.acknowledged_at is None:
            incident.acknowledged_at = now
        elif req.status == "resolved" and incident.resolved_at is None:
            incident.resolved_at = now

        db.add(AuditEvent(
            incident_id=incident.id,
            actor_id=current_user.id,
            action="status_changed",
            detail=f"{old_status.value} -> {req.status}",
        ))

    if req.severity is not None:
        incident.severity = IncidentSeverity(req.severity)

    if req.assigned_to_id is not None:
        assignee = await db.execute(
            select(OrganizationMember).where(
                OrganizationMember.organization_id == membership.organization_id,
                OrganizationMember.user_id == req.assigned_to_id,
            )
        )
        if assignee.scalar_one_or_none() is None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Assignee must be a member of the organization",
            )
        incident.assigned_to_id = req.assigned_to_id
        db.add(AuditEvent(
            incident_id=incident.id,
            actor_id=current_user.id,
            action="assigned",
            detail=str(req.assigned_to_id),
        ))

    if req.description is not None:
        incident.description = req.description

    incident.updated_at = now
    return incident
