"""
Top-level API v1 router.
All feature routers are registered here and mounted under /api/v1.
"""
from fastapi import APIRouter

from app.api.v1.endpoints import health

api_router = APIRouter()

# ── Health & Readiness ────────────────────────────────────────────────────────
api_router.include_router(health.router, tags=["Health"])

# Phase 1+ routers will be registered here:
# api_router.include_router(auth.router,   prefix="/auth",    tags=["Auth"])
# api_router.include_router(logs.router,   prefix="/logs",    tags=["Logs"])
# api_router.include_router(incidents.router, prefix="/incidents", tags=["Incidents"])
