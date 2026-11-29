"""
Organization management endpoints.
"""
import uuid

from fastapi import APIRouter, Depends, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.dependencies import CurrentUser
from app.models.models import OrgRole
from app.schemas.schemas import (
    OrgCreateRequest,
    OrgResponse,
    ServiceCreateRequest,
    ServiceCreatedResponse,
    ServiceResponse,
)
from app.services.org_service import OrgService, ServiceMgmtService

router = APIRouter()


# ── Organizations ─────────────────────────────────────────────────────────────

@router.post(
    "",
    response_model=OrgResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a new organization",
)
async def create_org(
    req: OrgCreateRequest,
    current_user: CurrentUser,
    db: AsyncSession = Depends(get_db),
):
    org = await OrgService.create_org(db, req, current_user)
    return org


@router.get(
    "",
    response_model=list[OrgResponse],
    summary="List organizations the current user belongs to",
)
async def list_my_orgs(current_user: CurrentUser, db: AsyncSession = Depends(get_db)):
    return await OrgService.get_user_orgs(db, current_user.id)


@router.get(
    "/{org_id}",
    response_model=OrgResponse,
    summary="Get organization details",
)
async def get_org(
    org_id: uuid.UUID,
    current_user: CurrentUser,
    db: AsyncSession = Depends(get_db),
):
    # Verify membership implicitly by calling the service
    orgs = await OrgService.get_user_orgs(db, current_user.id)
    org_ids = {o.id for o in orgs}
    if org_id not in org_ids:
        from fastapi import HTTPException
        raise HTTPException(status_code=403, detail="Not a member of this organization")
    return await OrgService.get_org_or_404(db, org_id)


# ── Services ──────────────────────────────────────────────────────────────────

@router.post(
    "/{org_id}/services",
    response_model=ServiceCreatedResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Register a new monitored service",
)
async def create_service(
    org_id: uuid.UUID,
    req: ServiceCreateRequest,
    current_user: CurrentUser,
    db: AsyncSession = Depends(get_db),
):
    # Verify user is in this org
    orgs = await OrgService.get_user_orgs(db, current_user.id)
    org_ids = {o.id for o in orgs}
    if org_id not in org_ids:
        from fastapi import HTTPException
        raise HTTPException(status_code=403, detail="Not a member of this organization")

    service, raw_key = await ServiceMgmtService.create_service(db, org_id, req)
    return ServiceCreatedResponse(
        id=service.id,
        organization_id=service.organization_id,
        name=service.name,
        slug=service.slug,
        description=service.description,
        api_key_prefix=service.api_key_prefix,
        api_key=raw_key,
        status=service.status.value,
        is_active=service.is_active,
        last_seen_at=service.last_seen_at,
        created_at=service.created_at,
    )


@router.get(
    "/{org_id}/services",
    response_model=list[ServiceResponse],
    summary="List services in an organization",
)
async def list_services(
    org_id: uuid.UUID,
    current_user: CurrentUser,
    db: AsyncSession = Depends(get_db),
):
    orgs = await OrgService.get_user_orgs(db, current_user.id)
    org_ids = {o.id for o in orgs}
    if org_id not in org_ids:
        from fastapi import HTTPException
        raise HTTPException(status_code=403, detail="Not a member of this organization")
    return await ServiceMgmtService.get_org_services(db, org_id)


@router.post(
    "/{org_id}/services/{service_id}/rotate-key",
    response_model=ServiceCreatedResponse,
    summary="Rotate the API key for a service",
)
async def rotate_service_key(
    org_id: uuid.UUID,
    service_id: uuid.UUID,
    current_user: CurrentUser,
    db: AsyncSession = Depends(get_db),
):
    orgs = await OrgService.get_user_orgs(db, current_user.id)
    org_ids = {o.id for o in orgs}
    if org_id not in org_ids:
        from fastapi import HTTPException
        raise HTTPException(status_code=403, detail="Not a member of this organization")

    service, raw_key = await ServiceMgmtService.rotate_api_key(db, service_id, org_id)
    return ServiceCreatedResponse(
        id=service.id,
        organization_id=service.organization_id,
        name=service.name,
        slug=service.slug,
        description=service.description,
        api_key_prefix=service.api_key_prefix,
        api_key=raw_key,
        status=service.status.value,
        is_active=service.is_active,
        last_seen_at=service.last_seen_at,
        created_at=service.created_at,
    )
