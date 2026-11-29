"""
Organization and Service management service.
"""
import uuid

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import generate_api_key
from app.models.models import (
    Organization,
    OrganizationMember,
    OrgRole,
    Service,
    ServiceStatus,
    User,
)
from app.schemas.schemas import (
    OrgCreateRequest,
    ServiceCreateRequest,
    ServiceCreatedResponse,
    ServiceResponse,
)


class OrgService:

    @staticmethod
    async def create_org(db: AsyncSession, req: OrgCreateRequest, owner: User) -> Organization:
        # Check slug uniqueness
        existing = await db.execute(
            select(Organization).where(Organization.slug == req.slug)
        )
        if existing.scalar_one_or_none():
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Organization slug '{req.slug}' is already taken",
            )
        org = Organization(
            name=req.name,
            slug=req.slug,
            description=req.description,
        )
        db.add(org)
        await db.flush()

        # Add creator as owner
        db.add(OrganizationMember(
            organization_id=org.id,
            user_id=owner.id,
            role=OrgRole.OWNER,
        ))
        return org

    @staticmethod
    async def get_user_orgs(db: AsyncSession, user_id: uuid.UUID) -> list[Organization]:
        result = await db.execute(
            select(Organization)
            .join(OrganizationMember, OrganizationMember.organization_id == Organization.id)
            .where(
                OrganizationMember.user_id == user_id,
                Organization.is_active == True,
            )
        )
        return list(result.scalars().all())

    @staticmethod
    async def get_org_or_404(db: AsyncSession, org_id: uuid.UUID) -> Organization:
        result = await db.execute(
            select(Organization).where(
                Organization.id == org_id,
                Organization.is_active == True,
            )
        )
        org = result.scalar_one_or_none()
        if org is None:
            raise HTTPException(status_code=404, detail="Organization not found")
        return org

    @staticmethod
    async def add_member(
        db: AsyncSession,
        org_id: uuid.UUID,
        email: str,
        role: OrgRole = OrgRole.MEMBER,
    ) -> OrganizationMember:
        # Find user
        result = await db.execute(select(User).where(User.email == email.lower()))
        user = result.scalar_one_or_none()
        if user is None:
            raise HTTPException(status_code=404, detail="User not found")

        # Check not already a member
        existing = await db.execute(
            select(OrganizationMember).where(
                OrganizationMember.organization_id == org_id,
                OrganizationMember.user_id == user.id,
            )
        )
        if existing.scalar_one_or_none():
            raise HTTPException(status_code=409, detail="User is already a member")

        member = OrganizationMember(
            organization_id=org_id,
            user_id=user.id,
            role=role,
        )
        db.add(member)
        return member


class ServiceMgmtService:

    @staticmethod
    async def create_service(
        db: AsyncSession, org_id: uuid.UUID, req: ServiceCreateRequest
    ) -> tuple[Service, str]:
        """Returns (service, raw_api_key). Raw key shown once only."""
        # Check slug uniqueness within org
        existing = await db.execute(
            select(Service).where(
                Service.organization_id == org_id,
                Service.slug == req.slug,
            )
        )
        if existing.scalar_one_or_none():
            raise HTTPException(
                status_code=409,
                detail=f"A service with slug '{req.slug}' already exists in this organization",
            )

        raw_key, key_hash, key_prefix = generate_api_key()
        service = Service(
            organization_id=org_id,
            name=req.name,
            slug=req.slug,
            description=req.description,
            api_key_hash=key_hash,
            api_key_prefix=key_prefix,
            status=ServiceStatus.UNKNOWN,
        )
        db.add(service)
        await db.flush()
        return service, raw_key

    @staticmethod
    async def get_org_services(db: AsyncSession, org_id: uuid.UUID) -> list[Service]:
        result = await db.execute(
            select(Service).where(
                Service.organization_id == org_id,
                Service.is_active == True,
            ).order_by(Service.created_at.desc())
        )
        return list(result.scalars().all())

    @staticmethod
    async def rotate_api_key(
        db: AsyncSession, service_id: uuid.UUID, org_id: uuid.UUID
    ) -> tuple[Service, str]:
        result = await db.execute(
            select(Service).where(
                Service.id == service_id,
                Service.organization_id == org_id,
            )
        )
        service = result.scalar_one_or_none()
        if service is None:
            raise HTTPException(status_code=404, detail="Service not found")

        raw_key, key_hash, key_prefix = generate_api_key()
        service.api_key_hash = key_hash
        service.api_key_prefix = key_prefix
        return service, raw_key
