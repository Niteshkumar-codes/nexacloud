"""
NexaCloud Backend — Application entry point.
FastAPI app factory with middleware, routers, Prometheus metrics and startup events.
"""
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from prometheus_fastapi_instrumentator import Instrumentator

from app.core.config import settings
from app.api.v1.router import api_router
from app.core.database import engine
from app.core.redis_client import close_redis_pool, ping_redis
import app.models  # noqa: F401 — registers all ORM models with Base.metadata


# ── Lifespan (startup / shutdown hooks) ───────────────────────────────────────
@asynccontextmanager
async def lifespan(app: FastAPI):
    """Runs once on startup and once on shutdown."""
    import logging
    logging.basicConfig(
        level=getattr(logging, settings.LOG_LEVEL.upper(), logging.INFO),
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )
    logger = logging.getLogger("nexacloud")
    logger.info(f"🚀 {settings.APP_NAME} v{settings.APP_VERSION} starting — env={settings.APP_ENV}")

    redis_ok = await ping_redis()
    if redis_ok:
        logger.info("Redis connection: OK")
    else:
        logger.warning("Redis unavailable — stream publishing disabled (DB-only mode)")

    yield

    logger.info(f"👋 {settings.APP_NAME} shutting down")
    await close_redis_pool()
    await engine.dispose()


# ── App factory ───────────────────────────────────────────────────────────────
def create_app() -> FastAPI:
    app = FastAPI(
        title=settings.APP_NAME,
        description="AI-Powered Cloud Operations & Observability Platform",
        version=settings.APP_VERSION,
        docs_url="/docs",
        redoc_url="/redoc",
        openapi_url="/openapi.json",
        lifespan=lifespan,
    )

    # ── CORS ──────────────────────────────────────────────────────────────────
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.ALLOWED_ORIGINS,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type"],
    )

    # ── Routers ───────────────────────────────────────────────────────────────
    app.include_router(api_router, prefix=settings.API_PREFIX)

    # ── Prometheus metrics ────────────────────────────────────────────────────
    Instrumentator().instrument(app).expose(app, endpoint="/metrics")

    return app


app = create_app()
