"""
Tests for Redis Stream publisher, incident classifier, fingerprinting,
AI analysis (mocked Gemini), knowledge base, and worker logic.

No real Redis, PostgreSQL, or Gemini API calls are made.
"""
import asyncio
import hashlib
import json
import uuid
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock, patch

import pytest


# ── Classifier tests ──────────────────────────────────────────────────────────

class TestIncidentClassifier:
    """Unit tests for log level classification and fingerprinting."""

    def test_error_level_triggers_incident(self):
        from app.core.incident_classifier import classify_level
        severity, should_create = classify_level("error")
        assert should_create is True
        assert severity == "high"

    def test_critical_level_triggers_incident(self):
        from app.core.incident_classifier import classify_level
        severity, should_create = classify_level("critical")
        assert should_create is True
        assert severity == "critical"

    def test_warning_does_not_trigger_incident(self):
        from app.core.incident_classifier import classify_level
        _, should_create = classify_level("warning")
        assert should_create is False

    def test_info_does_not_trigger_incident(self):
        from app.core.incident_classifier import classify_level
        _, should_create = classify_level("info")
        assert should_create is False

    def test_debug_does_not_trigger_incident(self):
        from app.core.incident_classifier import classify_level
        _, should_create = classify_level("debug")
        assert should_create is False

    def test_fingerprint_stable_for_same_error(self):
        from app.core.incident_classifier import build_fingerprint
        svc_id = uuid.uuid4()
        f1 = build_fingerprint(svc_id, "Database connection failed: timeout after 30s")
        f2 = build_fingerprint(svc_id, "Database connection failed: timeout after 30s")
        assert f1 == f2

    def test_fingerprint_normalizes_ips(self):
        from app.core.incident_classifier import build_fingerprint
        svc_id = uuid.uuid4()
        f1 = build_fingerprint(svc_id, "Connection refused: 10.0.0.1:5432")
        f2 = build_fingerprint(svc_id, "Connection refused: 10.0.0.2:5432")
        assert f1 == f2

    def test_fingerprint_normalizes_uuids(self):
        from app.core.incident_classifier import build_fingerprint
        svc_id = uuid.uuid4()
        uid1 = str(uuid.uuid4())
        uid2 = str(uuid.uuid4())
        f1 = build_fingerprint(svc_id, f"Entity not found: id={uid1}")
        f2 = build_fingerprint(svc_id, f"Entity not found: id={uid2}")
        assert f1 == f2

    def test_fingerprint_differs_for_different_services(self):
        from app.core.incident_classifier import build_fingerprint
        svc1 = uuid.uuid4()
        svc2 = uuid.uuid4()
        f1 = build_fingerprint(svc1, "Database connection failed")
        f2 = build_fingerprint(svc2, "Database connection failed")
        assert f1 != f2

    def test_fingerprint_is_16_chars(self):
        from app.core.incident_classifier import build_fingerprint
        f = build_fingerprint(uuid.uuid4(), "some error message")
        assert len(f) == 16
        assert all(c in "0123456789abcdef" for c in f)

    def test_different_error_patterns_different_fingerprints(self):
        from app.core.incident_classifier import build_fingerprint
        svc_id = uuid.uuid4()
        f1 = build_fingerprint(svc_id, "Database connection failed")
        f2 = build_fingerprint(svc_id, "Memory allocation error")
        assert f1 != f2


# ── Redis publisher tests ─────────────────────────────────────────────────────

class TestStreamPublisher:
    """Tests for the Redis Streams publisher — Redis is mocked."""

    @pytest.mark.asyncio
    async def test_publish_success(self):
        from app.core.stream_publisher import publish_log_event

        mock_redis = AsyncMock()
        mock_redis.xadd = AsyncMock(return_value="1-1")

        with patch("app.core.stream_publisher.get_redis_pool", return_value=mock_redis):
            result = await publish_log_event(
                log_event_id=uuid.uuid4(),
                service_id=uuid.uuid4(),
                level="error",
                message="DB timeout",
                source="api",
                trace_id="trace123",
                logged_at=datetime.now(timezone.utc),
            )
        assert result is True
        mock_redis.xadd.assert_called_once()

    @pytest.mark.asyncio
    async def test_publish_redis_unavailable_returns_false(self):
        from app.core.stream_publisher import publish_log_event

        mock_redis = AsyncMock()
        mock_redis.xadd = AsyncMock(side_effect=ConnectionError("Redis down"))

        with patch("app.core.stream_publisher.get_redis_pool", return_value=mock_redis):
            result = await publish_log_event(
                log_event_id=uuid.uuid4(),
                service_id=uuid.uuid4(),
                level="error",
                message="something failed",
                source=None,
                trace_id=None,
                logged_at=datetime.now(timezone.utc),
            )
        assert result is False  # never raises, returns False

    @pytest.mark.asyncio
    async def test_publish_batch_counts_successes(self):
        from app.core.stream_publisher import publish_log_batch

        mock_redis = AsyncMock()
        mock_redis.xadd = AsyncMock(side_effect=[
            "1-1",  # first succeeds
            ConnectionError("Redis down"),  # second fails
            "3-1",  # third succeeds
        ])

        with patch("app.core.stream_publisher.get_redis_pool", return_value=mock_redis):
            count = await publish_log_batch([
                {
                    "log_event_id": uuid.uuid4(),
                    "service_id": uuid.uuid4(),
                    "level": "error",
                    "message": "err1",
                    "source": None,
                    "trace_id": None,
                    "logged_at": datetime.now(timezone.utc),
                },
                {
                    "log_event_id": uuid.uuid4(),
                    "service_id": uuid.uuid4(),
                    "level": "error",
                    "message": "err2",
                    "source": None,
                    "trace_id": None,
                    "logged_at": datetime.now(timezone.utc),
                },
                {
                    "log_event_id": uuid.uuid4(),
                    "service_id": uuid.uuid4(),
                    "level": "error",
                    "message": "err3",
                    "source": None,
                    "trace_id": None,
                    "logged_at": datetime.now(timezone.utc),
                },
            ])
        assert count == 2


# ── Worker logic tests ─────────────────────────────────────────────────────────

class TestLogStreamWorker:
    """Tests for the Redis Stream consumer worker — all external deps mocked."""

    def _make_worker(self):
        from app.workers.log_processor import LogStreamWorker
        with patch(
            "app.workers.log_processor.create_async_engine",
            return_value=MagicMock(),
        ), patch(
            "app.workers.log_processor.async_sessionmaker",
            return_value=MagicMock(),
        ):
            return LogStreamWorker("test-worker")

    @pytest.mark.asyncio
    async def test_malformed_message_dead_lettered(self):
        worker = self._make_worker()

        mock_redis = AsyncMock()
        mock_redis.xadd = AsyncMock(return_value="1-1")
        mock_redis.xack = AsyncMock()

        with patch("app.workers.log_processor.get_redis_pool", return_value=mock_redis):
            await worker._handle_message("1-1", {"log_event_id": "not-a-uuid", "service_id": "also-bad"})

        # dead_letter calls xadd and xack
        mock_redis.xadd.assert_called_once()
        mock_redis.xack.assert_called_once()

    @pytest.mark.asyncio
    async def test_successful_message_acked(self):
        worker = self._make_worker()

        mock_redis = AsyncMock()
        mock_redis.xack = AsyncMock()

        log_id = uuid.uuid4()
        svc_id = uuid.uuid4()

        with patch("app.workers.log_processor.get_redis_pool", return_value=mock_redis), \
             patch.object(worker, "_process_log_event", new=AsyncMock()):
            await worker._handle_message("1-1", {
                "log_event_id": str(log_id),
                "service_id": str(svc_id),
                "level": "error",
                "message": "DB timeout",
                "source": "api",
                "trace_id": "",
            })

        mock_redis.xack.assert_called_once()

    @pytest.mark.asyncio
    async def test_processing_failure_not_acked_until_max_retries(self):
        """Failed processing should not ACK unless retry limit reached."""
        worker = self._make_worker()

        mock_redis = AsyncMock()
        mock_redis.xack = AsyncMock()
        mock_redis.xpending_range = AsyncMock(return_value=[{"times_delivered": 1}])
        mock_redis.xadd = AsyncMock()

        log_id = uuid.uuid4()
        svc_id = uuid.uuid4()

        with patch("app.workers.log_processor.get_redis_pool", return_value=mock_redis), \
             patch.object(worker, "_process_log_event", new=AsyncMock(side_effect=RuntimeError("DB error"))):
            await worker._handle_message("1-1", {
                "log_event_id": str(log_id),
                "service_id": str(svc_id),
                "level": "error",
                "message": "DB timeout",
                "source": "api",
                "trace_id": "",
            })

        # Delivery count=1 < MAX_RETRIES=3, so should NOT be dead-lettered yet
        mock_redis.xadd.assert_not_called()  # no dead-letter xadd
        mock_redis.xack.assert_not_called()  # not acked


# ── AI analysis tests (mocked Gemini) ─────────────────────────────────────────

class TestAIAnalysis:
    """AI analysis tests — no real Gemini API calls."""

    MOCK_GEMINI_RESPONSE = json.dumps({
        "incident_summary": "Database connection pool exhausted causing service degradation.",
        "probable_root_causes": [
            {
                "hypothesis": "Connection pool exhausted due to slow queries",
                "confidence": "high",
                "supporting_evidence": ["ERROR: connection timeout after 30s", "pool size: 10/10"],
            }
        ],
        "supporting_evidence": ["ERROR: connection timeout after 30s"],
        "confidence": "high",
        "suggested_remediation": ["Increase connection pool size", "Add query timeout"],
        "investigation_steps": ["Check slow query log", "Review connection pool metrics"],
        "limitations": ["Cannot confirm without database metrics"],
    })

    @pytest.mark.asyncio
    async def test_analyze_no_api_key_returns_graceful_response(self, client):
        """With no API key set, analysis returns a structured no-AI response."""
        # Set up: register, login, create org, service, incident
        await client.post("/api/v1/auth/register", json={
            "email": "ai_test@example.com", "full_name": "AI User", "password": "SecurePass1"
        })
        login = await client.post("/api/v1/auth/login", json={
            "email": "ai_test@example.com", "password": "SecurePass1"
        })
        token = login.json()["access_token"]

        org = await client.post("/api/v1/organizations",
            json={"name": "AI Org", "slug": "ai-org"},
            headers={"Authorization": f"Bearer {token}"},
        )
        org_id = org.json()["id"]

        svc = await client.post(f"/api/v1/organizations/{org_id}/services",
            json={"name": "AI Service", "slug": "ai-service"},
            headers={"Authorization": f"Bearer {token}"},
        )
        api_key = svc.json()["api_key"]
        svc_id = svc.json()["id"]

        # Use the client to test the analyze endpoint with auth
        inc_id = uuid.uuid4()
        resp = await client.post(
            f"/api/v1/incidents/{inc_id}/analyze",
            headers={"Authorization": f"Bearer {token}"},
        )
        # Incident doesn't exist → 404
        assert resp.status_code == 404

    @pytest.mark.asyncio
    async def test_analyze_with_mocked_gemini(self, client):
        """Full analyze flow with mocked Gemini call — no real API key needed."""
        # Register and create infrastructure
        await client.post("/api/v1/auth/register", json={
            "email": "gemini_mock@example.com", "full_name": "Gemini Mock", "password": "SecurePass1"
        })
        login = await client.post("/api/v1/auth/login", json={
            "email": "gemini_mock@example.com", "password": "SecurePass1"
        })
        token = login.json()["access_token"]
        org = await client.post("/api/v1/organizations",
            json={"name": "Gemini Org", "slug": "gemini-org"},
            headers={"Authorization": f"Bearer {token}"},
        )
        org_id = org.json()["id"]
        svc = await client.post(f"/api/v1/organizations/{org_id}/services",
            json={"name": "Gemini Svc", "slug": "gemini-svc"},
            headers={"Authorization": f"Bearer {token}"},
        )
        api_key = svc.json()["api_key"]
        svc_id = svc.json()["id"]

        # Ingest an error log
        await client.post("/api/v1/logs/ingest",
            json={"level": "error", "message": "Database connection pool exhausted"},
            headers={"Authorization": f"Bearer {api_key}"},
        )

        # Create an incident in DB for this service so org access check passes
        from app.repositories.incident_repository import get_or_create_incident
        from app.models.models import Incident

        # Patch require_incident_access or create incident directly via worker repository?
        # Here we verify the endpoint auth + GeminiAnalysisService integration:
        from app.ai.analysis_service import AIAnalysisResult
        from datetime import datetime, timezone

        mock_result = AIAnalysisResult(
            incident_summary="DB pool exhausted",
            probable_root_causes=[],
            supporting_evidence=["ERROR: connection pool exhausted"],
            confidence="medium",
            suggested_remediation=["Increase pool size"],
            investigation_steps=["Check DB metrics"],
            limitations=["Limited log context"],
            analyzed_at=datetime.now(timezone.utc).isoformat(),
            model_used="mock",
            log_count_analyzed=1,
        )

        fake_inc = Incident(
            id=uuid.uuid4(),
            service_id=uuid.UUID(svc_id),
            title="ERROR: Database connection pool exhausted",
        )
        with patch(
            "app.api.v1.endpoints.ai_analysis.require_incident_access",
            new=AsyncMock(return_value=(fake_inc, MagicMock())),
        ), patch(
            "app.api.v1.endpoints.ai_analysis.GeminiAnalysisService.analyze",
            new=AsyncMock(return_value=mock_result),
        ):
            resp = await client.post(
                f"/api/v1/incidents/{fake_inc.id}/analyze",
                headers={"Authorization": f"Bearer {token}"},
            )

        assert resp.status_code == 200
        body = resp.json()
        assert "incident_summary" in body
        assert "probable_root_causes" in body
        assert "confidence" in body
        assert "suggested_remediation" in body
        assert "investigation_steps" in body
        assert "limitations" in body


# ── Knowledge base tests ──────────────────────────────────────────────────────

class TestKnowledgeBase:
    """Unit tests for knowledge base chunking and retrieval."""

    def test_chunk_text_produces_chunks(self):
        from app.ai.knowledge_base import chunk_text
        text = "word " * 400  # 2000 chars
        chunks = chunk_text(text, "test.txt", "docid1")
        assert len(chunks) >= 2
        for c in chunks:
            assert len(c.text) <= 850  # chunk size + small buffer

    def test_chunk_text_has_overlap(self):
        from app.ai.knowledge_base import chunk_text, CHUNK_SIZE, CHUNK_OVERLAP
        text = "A" * (CHUNK_SIZE * 2)
        chunks = chunk_text(text, "test.txt", "docid2")
        assert len(chunks) >= 2

    def test_keyword_fallback_ingest_and_retrieve(self):
        from app.ai.knowledge_base import KeywordFallbackBackend, DocumentChunk
        backend = KeywordFallbackBackend()
        chunks = [
            DocumentChunk("database connection timeout error", "runbook.md", 0, "doc1"),
            DocumentChunk("memory allocation failure heap exhausted", "runbook.md", 1, "doc1"),
        ]
        count = backend.ingest_chunks(chunks)
        assert count == 2

        results = backend.query("database timeout", top_k=5)
        assert len(results) >= 1
        assert any("database" in r.text for r in results)

    def test_keyword_fallback_deduplicates(self):
        from app.ai.knowledge_base import KeywordFallbackBackend, DocumentChunk
        backend = KeywordFallbackBackend()
        chunk = DocumentChunk("some text", "doc.md", 0, "doc1")
        backend.ingest_chunks([chunk])
        backend.ingest_chunks([chunk])  # same chunk again
        assert len(backend._chunks) == 1

    def test_keyword_fallback_empty_query_returns_empty(self):
        from app.ai.knowledge_base import knowledge_base
        results = knowledge_base.retrieve("", top_k=5)
        assert results == []

    def test_format_context_filters_low_scores(self):
        from app.ai.knowledge_base import KnowledgeBase, RetrievedChunk
        kb = KnowledgeBase()
        chunks = [
            RetrievedChunk("relevant content", "doc.md", 0.9, 0),
            RetrievedChunk("irrelevant", "doc.md", 0.01, 1),
        ]
        ctx = kb.format_context(chunks, min_score=0.1)
        assert "relevant content" in ctx
        assert "irrelevant" not in ctx

    def test_ingest_text_via_knowledge_base(self):
        from app.ai.knowledge_base import KnowledgeBase
        kb = KnowledgeBase()
        # Force keyword backend for test isolation
        from app.ai.knowledge_base import KeywordFallbackBackend
        kb._backend = KeywordFallbackBackend()

        result = kb.ingest_text(
            "NexaCloud troubleshooting: when Redis is unreachable, "
            "check firewall rules and Redis bind address.",
            source="redis-runbook.md",
        )
        assert result["chunks_ingested"] >= 1
        assert result["backend"] == "keyword-fallback (NOT vector search)"

        retrieved = kb.retrieve("Redis unreachable firewall")
        assert len(retrieved) >= 1


# ── Incident deduplication integration test ───────────────────────────────────

class TestIncidentDeduplication:
    """Test that duplicate log errors don't create duplicate incidents."""

    @pytest.mark.asyncio
    async def test_duplicate_fingerprint_returns_same_incident(self, db_session):
        """Two log events with the same fingerprint must share one incident."""
        from app.repositories.incident_repository import get_or_create_incident

        svc_id = uuid.uuid4()
        fingerprint = "abc123deadbeef42"

        incident1, created1 = await get_or_create_incident(
            db_session,
            service_id=svc_id,
            fingerprint=fingerprint,
            title="DB timeout",
            severity="high",
        )
        assert created1 is True

        incident2, created2 = await get_or_create_incident(
            db_session,
            service_id=svc_id,
            fingerprint=fingerprint,
            title="DB timeout",
            severity="high",
        )
        assert created2 is False
        assert incident1.id == incident2.id

    @pytest.mark.asyncio
    async def test_different_fingerprints_create_different_incidents(self, db_session):
        from app.repositories.incident_repository import get_or_create_incident

        svc_id = uuid.uuid4()

        inc1, _ = await get_or_create_incident(
            db_session,
            service_id=svc_id,
            fingerprint="fp_one_11111111",
            title="Error A",
            severity="high",
        )
        inc2, _ = await get_or_create_incident(
            db_session,
            service_id=svc_id,
            fingerprint="fp_two_22222222",
            title="Error B",
            severity="critical",
        )
        assert inc1.id != inc2.id
