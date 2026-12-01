# ─────────────────────────────────────────────────────────────────────────────
# NexaCloud Backend — Dockerfile
# Multi-stage: builder + slim runtime
# ─────────────────────────────────────────────────────────────────────────────

FROM python:3.11-slim AS builder

WORKDIR /build
COPY requirements.txt .
RUN pip install --no-cache-dir --prefix=/install -r requirements.txt


FROM python:3.11-slim

# Non-root user for security
RUN useradd -m -u 1000 appuser

WORKDIR /app

# Copy installed packages
COPY --from=builder /install /usr/local

# Copy application code
COPY --chown=appuser:appuser . .

# Create data directory for ChromaDB
RUN mkdir -p /app/data/chromadb && chown appuser:appuser /app/data/chromadb

USER appuser

EXPOSE 8000

# Run migrations and start the FastAPI server
CMD ["sh", "-c", "alembic upgrade head && uvicorn app.main:app --host 0.0.0.0 --port 8000 --workers 1"]
