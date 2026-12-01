"""
Knowledge base management endpoints.
POST /api/v1/knowledge/ingest      — ingest a document from text
POST /api/v1/knowledge/ingest/file — upload and ingest a file
POST /api/v1/knowledge/query       — test retrieval
GET  /api/v1/knowledge/status      — backend info
"""
import logging
import os
import tempfile

from fastapi import APIRouter, File, HTTPException, UploadFile, status
from pydantic import BaseModel, Field

from app.ai.knowledge_base import knowledge_base
from app.core.config import settings
from app.core.dependencies import CurrentUser
from app.models.models import UserRole

logger = logging.getLogger(__name__)
router = APIRouter()

_ALLOWED_EXTENSIONS = (".txt", ".md", ".rst", ".pdf")


def _require_writer_role(user: CurrentUser) -> None:
    if user.system_role == UserRole.VIEWER:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Viewer role cannot modify the knowledge base",
        )


class IngestTextRequest(BaseModel):
    text: str = Field(..., min_length=10, max_length=200_000)
    source: str = Field(..., min_length=1, max_length=200)


class QueryRequest(BaseModel):
    query: str = Field(..., min_length=3, max_length=1000)
    top_k: int = Field(default=5, ge=1, le=20)


@router.get("/status", summary="Knowledge base backend status")
async def kb_status(_current_user: CurrentUser):
    return {"backend": knowledge_base.backend_name, "status": "ready"}


@router.post("/ingest", summary="Ingest raw text into knowledge base")
async def ingest_text(req: IngestTextRequest, current_user: CurrentUser):
    _require_writer_role(current_user)
    try:
        return knowledge_base.ingest_text(req.text, req.source)
    except Exception as exc:
        logger.error("Knowledge base text ingest failed: %s", exc, exc_info=True)
        raise HTTPException(status_code=500, detail="Failed to ingest document")


@router.post("/ingest/file", summary="Upload and ingest a document (txt, md, rst, pdf)")
async def ingest_file(current_user: CurrentUser, file: UploadFile = File(...)):
    _require_writer_role(current_user)

    safe_name = os.path.basename(file.filename or "doc.txt")
    suffix = os.path.splitext(safe_name)[1].lower()
    if suffix not in _ALLOWED_EXTENSIONS:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported file type '{suffix}'. Use .txt, .md, .rst or .pdf",
        )

    # Read up to MAX_UPLOAD_BYTES + 1 to enforce upload size limit without OOM
    content = await file.read(settings.MAX_UPLOAD_BYTES + 1)
    if len(content) > settings.MAX_UPLOAD_BYTES:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=f"File exceeds maximum allowed size of {settings.MAX_UPLOAD_BYTES // (1024 * 1024)} MiB",
        )
    if not content.strip():
        raise HTTPException(status_code=400, detail="Uploaded file is empty")

    with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as tmp:
        tmp.write(content)
        tmp_path = tmp.name

    try:
        return knowledge_base.ingest_file(tmp_path, source_name=safe_name)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except RuntimeError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        logger.error("Knowledge base file ingest failed: %s", exc, exc_info=True)
        raise HTTPException(status_code=500, detail="Failed to ingest uploaded file")
    finally:
        try:
            os.unlink(tmp_path)
        except OSError:
            pass


@router.post("/query", summary="Test retrieval from knowledge base")
async def query_kb(req: QueryRequest, _current_user: CurrentUser):
    chunks = knowledge_base.retrieve(req.query, top_k=req.top_k)
    return {
        "query": req.query,
        "backend": knowledge_base.backend_name,
        "results": [c.to_dict() for c in chunks],
    }
