"""
Top-level API v1 router.
All feature routers are registered here and mounted under /api/v1.
"""
from fastapi import APIRouter

from app.api.v1.endpoints import auth, health, incidents, logs, organizations

api_router = APIRouter()

# ── Health & Readiness ────────────────────────────────────────────────────────
api_router.include_router(health.router, tags=["Health"])

# ── Authentication ────────────────────────────────────────────────────────────
api_router.include_router(auth.router, prefix="/auth", tags=["Authentication"])

# ── Organizations & Services ──────────────────────────────────────────────────
api_router.include_router(
    organizations.router, prefix="/organizations", tags=["Organizations", "Services"]
)

# ── Log Ingestion ─────────────────────────────────────────────────────────────
api_router.include_router(logs.router, prefix="/logs", tags=["Logs"])

# ── Incidents ─────────────────────────────────────────────────────────────────
api_router.include_router(incidents.router, prefix="/incidents", tags=["Incidents"])
