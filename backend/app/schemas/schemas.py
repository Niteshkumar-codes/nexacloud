"""
Pydantic schemas for authentication and user management.
"""
import json
import uuid
from datetime import datetime

from pydantic import BaseModel, EmailStr, Field, computed_field, field_validator


# ── Registration ──────────────────────────────────────────────────────────────

class UserRegisterRequest(BaseModel):
    email: EmailStr
    full_name: str = Field(..., min_length=2, max_length=200)
    password: str = Field(..., min_length=8, max_length=72)

    @field_validator("password")
    @classmethod
    def password_strength(cls, v: str) -> str:
        if not any(c.isupper() for c in v):
            raise ValueError("Password must contain at least one uppercase letter")
        if not any(c.isdigit() for c in v):
            raise ValueError("Password must contain at least one digit")
        return v


# ── Login ─────────────────────────────────────────────────────────────────────

class UserLoginRequest(BaseModel):
    email: EmailStr
    password: str


class TokenResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    expires_in: int  # seconds


class RefreshRequest(BaseModel):
    refresh_token: str


# ── User response (never expose hashed_password) ──────────────────────────────

class UserResponse(BaseModel):
    id: uuid.UUID
    email: str
    full_name: str
    system_role: str
    is_active: bool
    is_verified: bool
    created_at: datetime

    model_config = {"from_attributes": True}


class UserUpdateRequest(BaseModel):
    full_name: str | None = Field(None, min_length=2, max_length=200)


# ── Organization ──────────────────────────────────────────────────────────────

class OrgCreateRequest(BaseModel):
    name: str = Field(..., min_length=2, max_length=120)
    slug: str = Field(..., min_length=2, max_length=80, pattern=r"^[a-z0-9-]+$")
    description: str | None = Field(None, max_length=500)


class OrgResponse(BaseModel):
    id: uuid.UUID
    name: str
    slug: str
    description: str | None
    is_active: bool
    created_at: datetime

    model_config = {"from_attributes": True}


class OrgMemberResponse(BaseModel):
    user_id: uuid.UUID
    email: str
    full_name: str
    role: str
    joined_at: datetime

    model_config = {"from_attributes": True}


# ── Service ───────────────────────────────────────────────────────────────────

class ServiceCreateRequest(BaseModel):
    name: str = Field(..., min_length=2, max_length=120)
    slug: str = Field(..., min_length=2, max_length=80, pattern=r"^[a-z0-9-]+$")
    description: str | None = Field(None, max_length=500)


class ServiceResponse(BaseModel):
    id: uuid.UUID
    organization_id: uuid.UUID
    name: str
    slug: str
    description: str | None
    api_key_prefix: str
    status: str
    is_active: bool
    last_seen_at: datetime | None
    created_at: datetime

    model_config = {"from_attributes": True}


class ServiceCreatedResponse(ServiceResponse):
    """Returned once only — includes the raw API key."""
    api_key: str  # shown to user once, not stored


# ── Log ingestion ─────────────────────────────────────────────────────────────

class LogIngestRequest(BaseModel):
    level: str = Field(default="info", pattern=r"^(debug|info|warning|error|critical)$")
    message: str = Field(..., min_length=1, max_length=10_000)
    source: str | None = Field(None, max_length=255)
    trace_id: str | None = Field(None, max_length=64)
    timestamp: datetime | None = None
    metadata: dict | None = None


class LogBatchIngestRequest(BaseModel):
    logs: list[LogIngestRequest] = Field(..., min_length=1, max_length=100)


class LogResponse(BaseModel):
    id: uuid.UUID
    service_id: uuid.UUID
    level: str
    message: str
    source: str | None
    trace_id: str | None
    logged_at: datetime
    ingested_at: datetime

    model_config = {"from_attributes": True}


class LogIngestResponse(BaseModel):
    accepted: int
    ids: list[uuid.UUID]


# ── Incidents ─────────────────────────────────────────────────────────────────

class IncidentResponse(BaseModel):
    id: uuid.UUID
    service_id: uuid.UUID
    title: str
    description: str | None
    severity: str
    status: str
    fingerprint: str | None
    ai_analysis_json: str | None = Field(default=None, exclude=True)
    assigned_to_id: uuid.UUID | None
    detected_at: datetime
    acknowledged_at: datetime | None
    resolved_at: datetime | None
    created_at: datetime
    updated_at: datetime

    @computed_field
    @property
    def ai_analysis(self) -> dict | None:
        if not self.ai_analysis_json:
            return None
        try:
            return json.loads(self.ai_analysis_json)
        except (TypeError, ValueError):
            return None

    model_config = {"from_attributes": True}


class IncidentUpdateRequest(BaseModel):
    status: str | None = Field(None, pattern=r"^(acknowledged|investigating|resolved|closed)$")
    severity: str | None = Field(None, pattern=r"^(critical|high|medium|low)$")
    assigned_to_id: uuid.UUID | None = None
    description: str | None = Field(None, max_length=2000)


# ── Pagination ────────────────────────────────────────────────────────────────

class PaginatedResponse(BaseModel):
    items: list
    total: int
    page: int
    page_size: int
    pages: int
