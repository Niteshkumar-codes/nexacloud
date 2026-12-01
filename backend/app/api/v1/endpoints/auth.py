"""
Authentication endpoints: register, login, refresh, logout, /me.
"""
from typing import Annotated

from fastapi import APIRouter, Depends, Header, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.database import get_db
from app.core.dependencies import CurrentUser
from app.core.rate_limit import rate_limit
from app.schemas.schemas import (
    RefreshRequest,
    TokenResponse,
    UserLoginRequest,
    UserRegisterRequest,
    UserResponse,
    UserUpdateRequest,
)
from app.services.auth_service import AuthService

router = APIRouter()
_auth_rate_limit = rate_limit("auth", settings.RATE_LIMIT_AUTH_PER_MINUTE, 60)


@router.post(
    "/register",
    response_model=UserResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Register a new user account",
    dependencies=[Depends(_auth_rate_limit)],
)
async def register(req: UserRegisterRequest, db: AsyncSession = Depends(get_db)):
    user = await AuthService.register(db, req)
    return user


@router.post(
    "/login",
    response_model=TokenResponse,
    summary="Authenticate and receive JWT tokens",
    dependencies=[Depends(_auth_rate_limit)],
)
async def login(req: UserLoginRequest, db: AsyncSession = Depends(get_db)):
    return await AuthService.login(db, req.email, req.password)


@router.post(
    "/refresh",
    response_model=TokenResponse,
    summary="Exchange a refresh token for a new token pair",
    dependencies=[Depends(_auth_rate_limit)],
)
async def refresh_token(req: RefreshRequest, db: AsyncSession = Depends(get_db)):
    return await AuthService.refresh(db, req.refresh_token)


@router.post(
    "/logout",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Revoke the current refresh token and optional access token",
)
async def logout(
    req: RefreshRequest,
    authorization: Annotated[str | None, Header()] = None,
    db: AsyncSession = Depends(get_db),
):
    raw_access = None
    if authorization and authorization.startswith("Bearer "):
        raw_access = authorization.removeprefix("Bearer ").strip()
    await AuthService.logout(db, req.refresh_token, raw_access_token=raw_access)


@router.get(
    "/me",
    response_model=UserResponse,
    summary="Get the currently authenticated user",
)
async def get_me(current_user: CurrentUser):
    return current_user


@router.patch(
    "/me",
    response_model=UserResponse,
    summary="Update the currently authenticated user's profile",
)
async def update_me(
    req: UserUpdateRequest,
    current_user: CurrentUser,
    db: AsyncSession = Depends(get_db),
):
    if req.full_name is not None:
        current_user.full_name = req.full_name
    return current_user
