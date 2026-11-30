"""
AI analysis endpoint appended to the incidents router.
POST /api/v1/incidents/{incident_id}/analyze
"""
import uuid

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.analysis_service import AIAnalysisResult, GeminiAnalysisService
from app.ai.knowledge_base import knowledge_base
from app.core.database import get_db

# This router is imported and mounted in incidents.py
analyze_router = APIRouter()


@analyze_router.post(
    "/{incident_id}/analyze",
    response_model=AIAnalysisResult,
    summary="AI root-cause analysis for an incident",
    description=(
        "Retrieves incident context, relevant log events, and documentation, "
        "then calls Gemini to generate a structured root-cause analysis. "
        "Analysis is persisted to the incident record. "
        "Requires GEMINI_API_KEY to be set in environment."
    ),
)
async def analyze_incident(
    incident_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
):
    """
    Run AI root-cause analysis.

    - Loads incident and log evidence from PostgreSQL.
    - Retrieves relevant troubleshooting docs from the knowledge base.
    - Sends context to Gemini for structured analysis.
    - Stores and returns the validated analysis.
    """
    # Retrieve RAG context if available
    rag_context: str | None = None
    try:
        from sqlalchemy import select as _select
        from app.models.models import Incident as _Incident
        result = await db.execute(_select(_Incident).where(_Incident.id == incident_id))
        inc = result.scalar_one_or_none()
        if inc:
            query = f"{inc.title} {inc.description or ''}"
            chunks = knowledge_base.retrieve(query, top_k=4)
            if chunks:
                rag_context = knowledge_base.format_context(chunks)
    except Exception:
        pass  # RAG failure must not block AI analysis

    return await GeminiAnalysisService.analyze(db, incident_id, rag_context=rag_context)
