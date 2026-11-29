"""
Auth service — register, login, refresh, logout.
"""
import uuid
from datetime import datetime, timezone

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.security import (
    create_access_token,
    create_refresh_token,
    hash_password,
    hash_api_key,
    verify_password,
)
from app.models.models import Organization, OrganizationMember, OrgRole, RefreshToken, User, UserRole
from app.schemas.schemas import (
    OrgCreateRequest,
    TokenResponse,
    UserRegisterRequest,
)


class AuthService:

    @staticmethod
    async def register(db: AsyncSession, req: UserRegisterRequest) -> User:
        """Create a new user. Raises 409 if email already exists."""
        existing = await db.execute(select(User).where(User.email == req.email.lower()))
        if existing.scalar_one_or_none():
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="A user with this email already exists",
            )
        user = User(
            email=req.email.lower(),
            full_name=req.full_name,
            hashed_password=hash_password(req.password),
            system_role=UserRole.DEVELOPER,
            is_active=True,
            is_verified=False,
        )
        db.add(user)
        await db.flush()  # get user.id before commit
        return user

    @staticmethod
    async def login(db: AsyncSession, email: str, password: str) -> TokenResponse:
        result = await db.execute(select(User).where(User.email == email.lower()))
        user = result.scalar_one_or_none()

        # Constant-time comparison to avoid timing attacks
        if user is None or not verify_password(password, user.hashed_password):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid email or password",
            )
        if not user.is_active:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Account is disabled",
            )

        # Update last login
        user.last_login_at = datetime.now(timezone.utc)

        access_token = create_access_token(user.id, user.email, user.system_role.value)
        raw_refresh, refresh_hash, expires_at = create_refresh_token()

        db.add(RefreshToken(
            user_id=user.id,
            token_hash=refresh_hash,
            expires_at=expires_at,
        ))

        return TokenResponse(
            access_token=access_token,
            refresh_token=raw_refresh,
            expires_in=settings.JWT_ACCESS_TOKEN_EXPIRE_MINUTES * 60,
        )

    @staticmethod
    async def refresh(db: AsyncSession, raw_refresh_token: str) -> TokenResponse:
        token_hash = hash_api_key(raw_refresh_token)  # sha256 reused
        result = await db.execute(
            select(RefreshToken).where(RefreshToken.token_hash == token_hash)
        )
        stored = result.scalar_one_or_none()
        if stored is None or stored.revoked:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid or revoked refresh token",
            )
        if stored.expires_at.replace(tzinfo=timezone.utc) < datetime.now(timezone.utc):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Refresh token expired",
            )

        # Rotate: revoke old, issue new
        stored.revoked = True

        result2 = await db.execute(select(User).where(User.id == stored.user_id))
        user = result2.scalar_one()

        access_token = create_access_token(user.id, user.email, user.system_role.value)
        raw_new, new_hash, new_expires = create_refresh_token()

        db.add(RefreshToken(
            user_id=user.id,
            token_hash=new_hash,
            expires_at=new_expires,
        ))

        return TokenResponse(
            access_token=access_token,
            refresh_token=raw_new,
            expires_in=settings.JWT_ACCESS_TOKEN_EXPIRE_MINUTES * 60,
        )

    @staticmethod
    async def logout(db: AsyncSession, raw_refresh_token: str) -> None:
        token_hash = hash_api_key(raw_refresh_token)
        result = await db.execute(
            select(RefreshToken).where(RefreshToken.token_hash == token_hash)
        )
        stored = result.scalar_one_or_none()
        if stored:
            stored.revoked = True
