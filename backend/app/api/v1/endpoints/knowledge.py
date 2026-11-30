"""
Knowledge base management endpoints.
POST /api/v1/knowledge/ingest     — ingest a document from text
POST /api/v1/knowledge/ingest/file — upload and ingest a file
POST /api/v1/knowledge/query      — test retrieval
GET  /api/v1/knowledge/status     — backend info
"""
import os
import tempfile

from fastapi import APIRouter, File, HTTPException, UploadFile
from pydantic import BaseModel, Field

from app.ai.knowledge_base import knowledge_base

router = APIRouter()


class IngestTextRequest(BaseModel):
    text: str = Field(..., min_length=10)
    source: str = Field(..., min_length=1, max_length=200)


class QueryRequest(BaseModel):
    query: str = Field(..., min_length=3)
    top_k: int = Field(default=5, ge=1, le=20)


@router.get("/status", summary="Knowledge base backend status")
async def kb_status():
    return {"backend": knowledge_base.backend_name, "status": "ready"}


@router.post("/ingest", summary="Ingest raw text into knowledge base")
async def ingest_text(req: IngestTextRequest):
    try:
        result = knowledge_base.ingest_text(req.text, req.source)
        return result
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))


@router.post("/ingest/file", summary="Upload and ingest a document (txt, md, pdf)")
async def ingest_file(file: UploadFile = File(...)):
    suffix = os.path.splitext(file.filename or "doc.txt")[1].lower()
    if suffix not in (".txt", ".md", ".rst", ".pdf"):
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported file type {suffix}. Use .txt, .md, .rst or .pdf",
        )
    # Write to temp file
    with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as tmp:
        content = await file.read()
        tmp.write(content)
        tmp_path = tmp.name

    try:
        result = knowledge_base.ingest_file(tmp_path, source_name=file.filename)
        return result
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))
    finally:
        try:
            os.unlink(tmp_path)
        except OSError:
            pass


@router.post("/query", summary="Test retrieval from knowledge base")
async def query_kb(req: QueryRequest):
    chunks = knowledge_base.retrieve(req.query, top_k=req.top_k)
    return {
        "query": req.query,
        "backend": knowledge_base.backend_name,
        "results": [c.to_dict() for c in chunks],
    }
