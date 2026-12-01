"""
Gemini AI Root-Cause Analysis Service.

Retrieves incident context, relevant log events, and service information,
then sends them to Gemini for structured root-cause analysis.

Design decisions:
- API key is loaded from settings; missing key returns a 503 gracefully.
- All evidence references actual log data — no fabrication.
- AI analysis is clearly labelled as hypotheses, not confirmed causes.
- Responses are validated with Pydantic before being stored.
- Analysis is stored in the incident's ai_analysis_json column.
- The AI is never allowed to execute infrastructure commands.
"""
import asyncio
import json
import logging
import uuid
from datetime import datetime, timezone
from typing import Optional

from pydantic import BaseModel, Field
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models.models import Incident, LogEvent, Service

logger = logging.getLogger(__name__)


# ── Response schema (validated before storage) ────────────────────────────────

class RootCauseHypothesis(BaseModel):
    hypothesis: str
    confidence: str = Field(description="high | medium | low")
    supporting_evidence: list[str] = Field(default_factory=list)


class AIAnalysisResult(BaseModel):
    incident_summary: str
    probable_root_causes: list[RootCauseHypothesis]
    supporting_evidence: list[str]
    confidence: str = Field(description="overall confidence: high | medium | low")
    suggested_remediation: list[str]
    investigation_steps: list[str]
    limitations: list[str]
    analyzed_at: str
    model_used: str
    log_count_analyzed: int


# ── Fallback when no AI key is available ──────────────────────────────────────

def _no_ai_response(incident: Incident, log_count: int) -> AIAnalysisResult:
    return AIAnalysisResult(
        incident_summary=(
            f"Incident '{incident.title}' on service {incident.service_id}. "
            "AI analysis unavailable — no Gemini API key configured."
        ),
        probable_root_causes=[],
        supporting_evidence=[],
        confidence="low",
        suggested_remediation=[
            "Configure GEMINI_API_KEY in environment to enable AI analysis.",
            "Review logs manually using the log viewer.",
        ],
        investigation_steps=[
            "Check recent logs for the affected service.",
            "Review service health metrics.",
            "Examine recent deployments.",
        ],
        limitations=[
            "AI analysis disabled: GEMINI_API_KEY not set.",
        ],
        analyzed_at=datetime.now(timezone.utc).isoformat(),
        model_used="none",
        log_count_analyzed=log_count,
    )


# ── Main analysis service ─────────────────────────────────────────────────────

class GeminiAnalysisService:

    @staticmethod
    async def analyze(
        db: AsyncSession,
        incident_id: uuid.UUID,
        rag_context: Optional[str] = None,
    ) -> AIAnalysisResult:
        """
        Perform AI root-cause analysis for an incident.

        Steps:
        1. Load incident from DB (404 if not found).
        2. Load relevant log events (up to 50 most recent ERROR/CRITICAL).
        3. Collect service context.
        4. Optionally include RAG-retrieved documentation.
        5. Call Gemini.
        6. Parse and validate the structured response.
        7. Persist analysis to incident.ai_analysis_json.
        8. Return validated AIAnalysisResult.
        """
        # 1. Load incident
        result = await db.execute(select(Incident).where(Incident.id == incident_id))
        incident = result.scalar_one_or_none()
        if incident is None:
            from fastapi import HTTPException
            raise HTTPException(status_code=404, detail="Incident not found")

        # 2. Load service
        svc_result = await db.execute(select(Service).where(Service.id == incident.service_id))
        service = svc_result.scalar_one_or_none()

        # 3. Load relevant log events (most recent ERROR/CRITICAL for this service)
        from app.models.models import LogLevel
        log_result = await db.execute(
            select(LogEvent)
            .where(
                LogEvent.service_id == incident.service_id,
                LogEvent.level.in_([LogLevel.ERROR, LogLevel.CRITICAL]),
            )
            .order_by(desc(LogEvent.logged_at))
            .limit(50)
        )
        log_events = list(log_result.scalars().all())

        # Format log events for the prompt
        log_lines = []
        for ev in log_events:
            log_lines.append(
                f"[{ev.logged_at.isoformat()}] [{ev.level.value.upper()}] "
                f"source={ev.source or 'unknown'} trace={ev.trace_id or '-'}\n"
                f"  {ev.message}"
            )
        log_text = "\n".join(log_lines) if log_lines else "No error/critical logs found."

        # 4. Build context
        service_context = (
            f"Service: {service.name} (slug={service.slug})"
            if service else f"Service ID: {incident.service_id}"
        )

        # 5. Check for API key
        if not settings.GEMINI_API_KEY:
            logger.info("GEMINI_API_KEY not set — returning no-AI response")
            analysis = _no_ai_response(incident, len(log_events))
            incident.ai_analysis_json = json.dumps(analysis.model_dump())
            return analysis

        # 6. Build prompt
        rag_section = (
            f"\n\nRelevant troubleshooting documentation:\n{rag_context}"
            if rag_context else ""
        )

        prompt = f"""You are an expert SRE (Site Reliability Engineer) performing root-cause analysis.
Analyze the following incident and provide a structured JSON response.

IMPORTANT RULES:
- Only reference evidence that appears in the provided logs. Never fabricate evidence.
- Clearly distinguish hypotheses from confirmed facts.
- Do not suggest executing infrastructure commands; only suggest investigative steps.
- If you cannot determine the root cause, say so explicitly in limitations.
- Use technical but accessible language.

INCIDENT DETAILS:
- ID: {incident.id}
- Title: {incident.title}
- Severity: {incident.severity.value}
- Status: {incident.status.value}
- Detected at: {incident.detected_at.isoformat()}
- Description: {incident.description or "None provided"}
- Fingerprint: {incident.fingerprint or "None"}

SERVICE CONTEXT:
{service_context}
{rag_section}

LOG EVIDENCE ({len(log_events)} entries):
{log_text}

Respond ONLY with valid JSON matching this exact schema:
{{
  "incident_summary": "...",
  "probable_root_causes": [
    {{
      "hypothesis": "...",
      "confidence": "high|medium|low",
      "supporting_evidence": ["log line or reference", ...]
    }}
  ],
  "supporting_evidence": ["direct quote or reference from logs", ...],
  "confidence": "high|medium|low",
  "suggested_remediation": ["action item 1", ...],
  "investigation_steps": ["step 1", ...],
  "limitations": ["what could not be determined and why", ...]
}}"""

        # 7. Call Gemini (run sync SDK call in a worker thread to keep loop non-blocking)
        try:
            import google.generativeai as genai
            genai.configure(api_key=settings.GEMINI_API_KEY)
            model = genai.GenerativeModel(settings.GEMINI_MODEL)

            response = await asyncio.to_thread(
                model.generate_content,
                prompt,
                generation_config=genai.GenerationConfig(
                    temperature=0.1,
                    max_output_tokens=2048,
                ),
            )
            raw_text = response.text.strip()

            # Strip markdown code fences if present
            if raw_text.startswith("```"):
                raw_text = raw_text.split("```", 2)[1]
                if raw_text.startswith("json"):
                    raw_text = raw_text[4:]
                raw_text = raw_text.rsplit("```", 1)[0].strip()

            parsed = json.loads(raw_text)

        except Exception as exc:
            logger.error("Gemini API call failed: %s", type(exc).__name__, exc_info=True)
            # Return structured error response — do not raise or leak raw SDK error details
            analysis = AIAnalysisResult(
                incident_summary=f"AI analysis failed: {type(exc).__name__}",
                probable_root_causes=[],
                supporting_evidence=[],
                confidence="low",
                suggested_remediation=["Retry AI analysis once rate limits reset."],
                investigation_steps=["Review logs manually."],
                limitations=[f"Gemini API error: {type(exc).__name__}"],
                analyzed_at=datetime.now(timezone.utc).isoformat(),
                model_used=settings.GEMINI_MODEL,
                log_count_analyzed=len(log_events),
            )
            incident.ai_analysis_json = json.dumps(analysis.model_dump())
            return analysis

        # 8. Validate with Pydantic
        try:
            analysis = AIAnalysisResult(
                **parsed,
                analyzed_at=datetime.now(timezone.utc).isoformat(),
                model_used=settings.GEMINI_MODEL,
                log_count_analyzed=len(log_events),
            )
        except Exception as exc:
            logger.error("Gemini response validation failed: %s\nRaw: %s", exc, raw_text)
            analysis = AIAnalysisResult(
                incident_summary="AI response could not be validated.",
                probable_root_causes=[],
                supporting_evidence=[],
                confidence="low",
                suggested_remediation=[],
                investigation_steps=[],
                limitations=[f"Response validation error: {exc}"],
                analyzed_at=datetime.now(timezone.utc).isoformat(),
                model_used=settings.GEMINI_MODEL,
                log_count_analyzed=len(log_events),
            )

        # 9. Persist to incident
        incident.ai_analysis_json = json.dumps(analysis.model_dump())

        logger.info(
            "AI analysis complete: incident=%s confidence=%s causes=%d",
            incident_id,
            analysis.confidence,
            len(analysis.probable_root_causes),
        )
        return analysis
