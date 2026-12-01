"""
FastAPI dependencies for authentication and authorization.
Injected via Depends() in route handlers.
"""
import uuid
from typing import Annotated

from fastapi import Depends, HTTPException, Security, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jose import JWTError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.redis_client import (
    get_redis_pool,
    is_redis_circuit_open,
    mark_redis_down,
    mark_redis_up,
)
from app.core.security import decode_access_token
from app.models.models import (
    Incident,
    OrganizationMember,
    OrgRole,
    RevokedToken,
    Service,
    User,
    UserRole,
)

bearer_scheme = HTTPBearer(auto_error=True)


async def _is_token_revoked(db: AsyncSession, jti: str | None) -> bool:
    if not jti:
        return False
    if not is_redis_circuit_open():
        try:
            r = get_redis_pool()
            exists = await r.exists(f"revoked:jti:{jti}")
            mark_redis_up()
            if exists:
                return True
        except Exception:
            mark_redis_down()
    res = await db.execute(select(RevokedToken.id).where(RevokedToken.jti == jti))
    return res.scalar_one_or_none() is not None


# ── Current user extraction ───────────────────────────────────────────────────

async def get_current_user(
    credentials: Annotated[HTTPAuthorizationCredentials, Security(bearer_scheme)],
    db: AsyncSession = Depends(get_db),
) -> User:
    """Extract and validate the JWT, return the User ORM object."""
    credentials_exc = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Invalid or expired authentication token",
        headers={"WWW-Authenticate": "Bearer"},
    )
    try:
        payload = decode_access_token(credentials.credentials)
        user_id_str: str | None = payload.get("sub")
        if user_id_str is None:
            raise credentials_exc
        user_id = uuid.UUID(user_id_str)
        jti: str | None = payload.get("jti")
    except (JWTError, ValueError):
        raise credentials_exc

    if await _is_token_revoked(db, jti):
        raise credentials_exc

    result = await db.execute(select(User).where(User.id == user_id))
    user = result.scalar_one_or_none()
    if user is None or not user.is_active:
        raise credentials_exc
    return user


# ── Role-based gates ──────────────────────────────────────────────────────────

async def require_system_admin(
    current_user: Annotated[User, Depends(get_current_user)],
) -> User:
    if current_user.system_role != UserRole.ADMIN:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="System admin role required",
        )
    return current_user


async def get_org_member(
    org_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: AsyncSession = Depends(get_db),
) -> OrganizationMember:
    """Verify the current user is a member of the given organization."""
    result = await db.execute(
        select(OrganizationMember).where(
            OrganizationMember.organization_id == org_id,
            OrganizationMember.user_id == current_user.id,
        )
    )
    membership = result.scalar_one_or_none()
    if membership is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You are not a member of this organization",
        )
    return membership


def require_org_role(*allowed_roles: OrgRole):
    """Factory: returns a dependency that checks the caller's org role."""
    async def _check(
        membership: Annotated[OrganizationMember, Depends(get_org_member)],
    ) -> OrganizationMember:
        if membership.role not in allowed_roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Required organization role: {[r.value for r in allowed_roles]}",
            )
        return membership
    return _check


async def require_service_access(
    db: AsyncSession,
    service_id: uuid.UUID,
    user: User,
    allowed_roles: tuple[OrgRole, ...] | None = None,
) -> tuple[Service, OrganizationMember]:
    """Load an active service and verify the caller's organization membership/role."""
    svc_result = await db.execute(
        select(Service).where(Service.id == service_id, Service.is_active == True)
    )
    service = svc_result.scalar_one_or_none()
    if service is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Service not found")

    mem_result = await db.execute(
        select(OrganizationMember).where(
            OrganizationMember.organization_id == service.organization_id,
            OrganizationMember.user_id == user.id,
        )
    )
    membership = mem_result.scalar_one_or_none()
    if membership is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You are not a member of this service's organization",
        )
    if allowed_roles is not None and membership.role not in allowed_roles:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Required organization role: {[r.value for r in allowed_roles]}",
        )
    return service, membership


async def require_incident_access(
    db: AsyncSession,
    incident_id: uuid.UUID,
    user: User,
    allowed_roles: tuple[OrgRole, ...] | None = None,
) -> tuple[Incident, OrganizationMember]:
    """Load an incident and verify the caller belongs to its organization."""
    inc_result = await db.execute(select(Incident).where(Incident.id == incident_id))
    incident = inc_result.scalar_one_or_none()
    if incident is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Incident not found")

    _, membership = await require_service_access(
        db, incident.service_id, user, allowed_roles=allowed_roles
    )
    return incident, membership


# ── Convenience type aliases ──────────────────────────────────────────────────
CurrentUser = Annotated[User, Depends(get_current_user)]
DbSession = Annotated[AsyncSession, Depends(get_db)]
