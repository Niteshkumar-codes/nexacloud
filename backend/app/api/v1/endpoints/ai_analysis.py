"""
AI analysis endpoint appended to the incidents router.
POST /api/v1/incidents/{incident_id}/analyze
"""
import uuid

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.analysis_service import AIAnalysisResult, GeminiAnalysisService
from app.ai.knowledge_base import knowledge_base
from app.core.config import settings
from app.core.database import get_db
from app.core.dependencies import CurrentUser, require_incident_access
from app.core.rate_limit import rate_limit
from app.models.models import OrgRole

analyze_router = APIRouter()
_ai_rate_limit = rate_limit("ai", settings.RATE_LIMIT_AI_PER_MINUTE, 60)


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
    dependencies=[Depends(_ai_rate_limit)],
)
async def analyze_incident(
    incident_id: uuid.UUID,
    current_user: CurrentUser,
    db: AsyncSession = Depends(get_db),
):
    """
    Run AI root-cause analysis (JWT + organization membership + write role required).
    """
    incident, _ = await require_incident_access(
        db,
        incident_id,
        current_user,
        allowed_roles=(OrgRole.OWNER, OrgRole.ADMIN, OrgRole.MEMBER),
    )

    # Retrieve RAG context if available
    rag_context: str | None = None
    try:
        query = f"{incident.title} {incident.description or ''}"
        chunks = knowledge_base.retrieve(query, top_k=4)
        if chunks:
            rag_context = knowledge_base.format_context(chunks)
    except Exception:
        pass  # RAG failure must not block AI analysis

    return await GeminiAnalysisService.analyze(db, incident_id, rag_context=rag_context)
