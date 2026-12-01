"""
Application configuration — reads from environment / .env file.
All settings are validated by Pydantic at startup.
"""
from functools import lru_cache
from typing import List

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """
    Central configuration object.

    Values are loaded (in priority order) from:
    1. Actual environment variables
    2. .env file (via python-dotenv under the hood)
    3. Default values defined here
    """

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # ── Application ───────────────────────────────────────────────────────────
    APP_NAME: str = "NexaCloud"
    APP_ENV: str = "development"
    APP_VERSION: str = "0.1.0"
    DEBUG: bool = False
    LOG_LEVEL: str = "INFO"

    # ── FastAPI Server ─────────────────────────────────────────────────────────
    API_HOST: str = "0.0.0.0"
    API_PORT: int = 8000
    API_PREFIX: str = "/api/v1"

    # ── PostgreSQL ────────────────────────────────────────────────────────────
    POSTGRES_HOST: str = "localhost"
    POSTGRES_PORT: int = 5432
    POSTGRES_DB: str = "nexacloud"
    POSTGRES_USER: str = "nexacloud_user"
    POSTGRES_PASSWORD: str = "change_me"
    DATABASE_URL: str = (
        "postgresql+asyncpg://nexacloud_user:change_me@localhost:5432/nexacloud"
    )

    # ── Redis ─────────────────────────────────────────────────────────────────
    REDIS_HOST: str = "localhost"
    REDIS_PORT: int = 6379
    REDIS_PASSWORD: str = ""
    REDIS_URL: str = "redis://localhost:6379"

    # ── JWT ───────────────────────────────────────────────────────────────────
    JWT_SECRET_KEY: str = "CHANGE_ME_in_production_min_32_chars"
    JWT_ALGORITHM: str = "HS256"
    JWT_ACCESS_TOKEN_EXPIRE_MINUTES: int = 30
    JWT_REFRESH_TOKEN_EXPIRE_DAYS: int = 7

    # ── Gemini AI ─────────────────────────────────────────────────────────────
    GEMINI_API_KEY: str = ""
    GEMINI_MODEL: str = "gemini-1.5-flash"

    # ── ChromaDB / Knowledge Base ─────────────────────────────────────────────
    CHROMADB_PERSIST_DIR: str = "./data/chromadb"
    CHROMADB_COLLECTION: str = "nexacloud_docs"
    MAX_UPLOAD_BYTES: int = 10 * 1024 * 1024  # 10 MiB

    # ── Rate Limiting ─────────────────────────────────────────────────────────
    RATE_LIMIT_ENABLED: bool = True
    RATE_LIMIT_AUTH_PER_MINUTE: int = 20
    RATE_LIMIT_INGEST_PER_MINUTE: int = 600
    RATE_LIMIT_AI_PER_MINUTE: int = 30

    # ── AWS ───────────────────────────────────────────────────────────────────
    AWS_REGION: str = "ap-south-1"
    AWS_ACCESS_KEY_ID: str = ""
    AWS_SECRET_ACCESS_KEY: str = ""
    S3_BUCKET_NAME: str = "nexacloud-logs"

    # ── CORS ──────────────────────────────────────────────────────────────────
    ALLOWED_ORIGINS: List[str] = [
        "http://localhost:3000",
        "http://localhost:5173",
    ]

    @model_validator(mode="after")
    def _validate_production_settings(self) -> "Settings":
        if self.APP_ENV == "production":
            weak_prefixes = ("change_me", "CHANGE_ME")
            if (
                not self.JWT_SECRET_KEY
                or self.JWT_SECRET_KEY.startswith(weak_prefixes)
                or len(self.JWT_SECRET_KEY) < 32
            ):
                raise ValueError(
                    "JWT_SECRET_KEY must be a strong secret (>= 32 chars) in production"
                )
        return self

    @property
    def is_production(self) -> bool:
        return self.APP_ENV == "production"

    @property
    def is_development(self) -> bool:
        return self.APP_ENV == "development"


@lru_cache
def get_settings() -> Settings:
    """
    Returns a cached Settings singleton.
    Using lru_cache means .env is only read once — not on every request.
    """
    return Settings()


# Module-level singleton — import this everywhere
settings: Settings = get_settings()
