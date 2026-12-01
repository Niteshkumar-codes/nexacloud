"""
End-to-end integration, transactional outbox reliability, security/RBAC,
RAG/ChromaDB adapter, and readiness tests.
"""
import io
import json
import uuid
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.config import Settings, settings
from app.core.database import Base, get_db
from app.core.outbox import flush_outbox_by_ids, relay_pending_outbox_events
from app.core.rate_limit import reset_in_memory_rate_limits
from app.core.security import create_refresh_token, hash_password
from app.main import create_app
from app.models.models import (
    AuditEvent,
    Incident,
    IncidentStatus,
    LogEvent,
    Organization,
    OrganizationMember,
    OrgRole,
    OutboxEvent,
    OutboxStatus,
    User,
    UserRole,
)
from app.workers.log_processor import DEAD_LETTER_KEY, STREAM_KEY, LogStreamWorker


class FakeRedisStreams:
    """In-memory Redis Streams + KV simulator for faithful worker E2E testing."""

    def __init__(self):
        self.streams: dict[str, list[tuple[str, dict]]] = {}
        self.groups: dict[tuple[str, str], dict] = {}
        self.kv: dict[str, str] = {}
        self.counters: dict[str, int] = {}
        self._seq = 0
        self.fail_writes = False

    async def ping(self) -> bool:
        if self.fail_writes:
            raise ConnectionError("Redis unavailable")
        return True

    async def aclose(self) -> None:
        return None

    async def exists(self, key: str) -> int:
        return 1 if key in self.kv else 0

    async def setex(self, key: str, _ttl: int, val: str) -> bool:
        self.kv[key] = val
        return True

    async def incr(self, key: str) -> int:
        self.counters[key] = self.counters.get(key, 0) + 1
        return self.counters[key]

    async def expire(self, _key: str, _ttl: int) -> bool:
        return True

    async def xadd(self, stream: str, fields: dict, **_kwargs) -> str:
        if self.fail_writes:
            raise ConnectionError("Redis unavailable")
        self._seq += 1
        msg_id = f"{self._seq}-0"
        self.streams.setdefault(stream, []).append((msg_id, dict(fields)))
        return msg_id

    async def xgroup_create(self, stream: str, group: str, id: str = "0", mkstream: bool = False):
        if mkstream:
            self.streams.setdefault(stream, [])
        key = (stream, group)
        if key in self.groups:
            raise RuntimeError("BUSYGROUP Consumer Group name already exists")
        self.groups[key] = {"cursor": 0, "pending": {}}

    async def xreadgroup(self, groupname: str, consumername: str, streams: dict, count: int = 10, block: int = 0):
        out = []
        for stream_name, _ in streams.items():
            g = self.groups[(stream_name, groupname)]
            msgs = self.streams.get(stream_name, [])
            cursor = g["cursor"]
            batch = msgs[cursor: cursor + count]
            if not batch:
                continue
            g["cursor"] += len(batch)
            for msg_id, fields in batch:
                g["pending"][msg_id] = {
                    "consumer": consumername,
                    "fields": fields,
                    "times_delivered": 1,
                    "idle_ms": 0,
                }
            out.append((stream_name, batch))
        return out

    async def xautoclaim(self, stream: str, group: str, consumer: str, min_idle_time: int, start_id: str = "0-0", count: int = 10):
        g = self.groups[(stream, group)]
        reclaimed = []
        for msg_id, meta in list(g["pending"].items()):
            if meta["idle_ms"] >= min_idle_time and len(reclaimed) < count:
                meta["consumer"] = consumer
                meta["times_delivered"] += 1
                meta["idle_ms"] = 0
                reclaimed.append((msg_id, meta["fields"]))
        return ("0-0", reclaimed, [])

    async def xpending_range(self, stream: str, group: str, min_id: str, max_id: str, count: int):
        g = self.groups[(stream, group)]
        if min_id in g["pending"]:
            return [{"message_id": min_id, "times_delivered": g["pending"][min_id]["times_delivered"]}]
        return []

    async def xack(self, stream: str, group: str, msg_id: str) -> int:
        g = self.groups[(stream, group)]
        return 1 if g["pending"].pop(msg_id, None) is not None else 0


@pytest.fixture
async def commit_env(tmp_path):
    """Isolated SQLite file DB with real commit semantics for E2E & outbox tests."""
    db_file = tmp_path / "e2e_test.db"
    db_url = f"sqlite+aiosqlite:///{db_file}"
    engine = create_async_engine(db_url, echo=False)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    session_factory = async_sessionmaker(
        bind=engine, class_=AsyncSession, expire_on_commit=False, autocommit=False, autoflush=False
    )
    fake_redis = FakeRedisStreams()

    app = create_app()

    async def override_get_db():
        async with session_factory() as session:
            try:
                yield session
                outbox_ids = list(session.info.pop("outbox_ids", []))
                await session.commit()
            except Exception:
                session.info.pop("outbox_ids", None)
                await session.rollback()
                raise
        if outbox_ids:
            await flush_outbox_by_ids(session_factory, outbox_ids)

    app.dependency_overrides[get_db] = override_get_db

    with patch("app.core.outbox.get_redis_pool", return_value=fake_redis), \
         patch("app.core.dependencies.get_redis_pool", return_value=fake_redis), \
         patch("app.core.rate_limit.get_redis_pool", return_value=fake_redis), \
         patch("app.services.auth_service.get_redis_pool", return_value=fake_redis), \
         patch("app.core.redis_client.get_redis_pool", return_value=fake_redis), \
         patch("app.workers.log_processor.get_redis_pool", return_value=fake_redis):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
            yield ac, session_factory, fake_redis, engine

    await engine.dispose()


async def _register_login(client: AsyncClient, email: str, name: str = "Test User") -> tuple[str, str]:
    r1 = await client.post("/api/v1/auth/register", json={
        "email": email, "full_name": name, "password": "SecurePass1"
    })
    assert r1.status_code == 201, r1.text
    r2 = await client.post("/api/v1/auth/login", json={
        "email": email, "password": "SecurePass1"
    })
    assert r2.status_code == 200, r2.text
    data = r2.json()
    return data["access_token"], data["refresh_token"]


class TestEndToEndWorkflow:
    """Full system integration: Auth -> Org -> Service -> Ingest -> Outbox -> Worker -> Incident -> RAG -> AI."""

    @pytest.mark.asyncio
    async def test_complete_observability_workflow(self, commit_env):
        client, session_factory, fake_redis, engine = commit_env
        token, _ = await _register_login(client, "sre@nexacloud.io", "SRE Lead")
        headers = {"Authorization": f"Bearer {token}"}

        # Create org & service
        org_resp = await client.post(
            "/api/v1/organizations",
            json={"name": "Prod Org", "slug": "prod-org"},
            headers=headers,
        )
        assert org_resp.status_code == 201
        org_id = org_resp.json()["id"]

        svc_resp = await client.post(
            f"/api/v1/organizations/{org_id}/services",
            json={"name": "Payments API", "slug": "payments-api"},
            headers=headers,
        )
        assert svc_resp.status_code == 201
        service_id = svc_resp.json()["id"]
        old_key = svc_resp.json()["api_key"]

        # Rotate key and confirm old key is rejected, new key works
        rot_resp = await client.post(
            f"/api/v1/organizations/{org_id}/services/{service_id}/rotate-key",
            headers=headers,
        )
        assert rot_resp.status_code == 200
        api_key = rot_resp.json()["api_key"]
        assert api_key != old_key

        old_ingest = await client.post(
            "/api/v1/logs/ingest",
            json={"level": "info", "message": "should fail"},
            headers={"Authorization": f"Bearer {old_key}"},
        )
        assert old_ingest.status_code == 401

        # Ingest INFO + two similar ERROR logs (different IPs)
        batch_resp = await client.post(
            "/api/v1/logs/ingest/batch",
            json={"logs": [
                {"level": "info", "message": "Healthcheck OK", "source": "http"},
                {"level": "error", "message": "PostgreSQL connection refused at 10.0.0.1:5432", "source": "db", "trace_id": "tr-1"},
                {"level": "error", "message": "PostgreSQL connection refused at 10.0.0.2:5432", "source": "db", "trace_id": "tr-2"},
            ]},
            headers={"Authorization": f"Bearer {api_key}"},
        )
        assert batch_resp.status_code == 202
        assert batch_resp.json()["accepted"] == 3

        # Confirm stored in DB & published via outbox to Redis stream
        async with session_factory() as db:
            logs = list((await db.execute(select(LogEvent).where(LogEvent.service_id == uuid.UUID(service_id)))).scalars().all())
            outbox = list((await db.execute(select(OutboxEvent))).scalars().all())
            assert len(logs) == 3
            assert all(not l.processed for l in logs)
            assert len(outbox) == 3
            assert all(o.status == OutboxStatus.PUBLISHED for o in outbox)
        assert len(fake_redis.streams.get(STREAM_KEY, [])) == 3

        # Run worker processing
        worker = LogStreamWorker("e2e-worker")
        worker._db_engine = engine
        worker._session_factory = session_factory
        await worker._ensure_consumer_group()
        await worker._process_new_messages()

        # Verify logs processed and deduplicated to ONE incident
        async with session_factory() as db:
            logs = list((await db.execute(select(LogEvent).where(LogEvent.service_id == uuid.UUID(service_id)))).scalars().all())
            incidents = list((await db.execute(select(Incident).where(Incident.service_id == uuid.UUID(service_id)))).scalars().all())
            assert all(l.processed for l in logs)
            assert len(incidents) == 1
            inc = incidents[0]
            assert inc.severity.value == "high"
            assert inc.status == IncidentStatus.OPEN

        # Query logs and incidents via API
        logs_api = await client.get(f"/api/v1/logs?service_id={service_id}", headers=headers)
        assert logs_api.status_code == 200
        assert len(logs_api.json()) == 3

        inc_list = await client.get(f"/api/v1/incidents?service_id={service_id}", headers=headers)
        assert inc_list.status_code == 200
        assert len(inc_list.json()) == 1
        inc_id = inc_list.json()[0]["id"]

        # Acknowledge and resolve incident
        ack = await client.patch(f"/api/v1/incidents/{inc_id}", json={"status": "acknowledged"}, headers=headers)
        assert ack.status_code == 200
        assert ack.json()["status"] == "acknowledged"
        assert ack.json()["acknowledged_at"] is not None

        res = await client.patch(f"/api/v1/incidents/{inc_id}", json={"status": "resolved"}, headers=headers)
        assert res.status_code == 200
        assert res.json()["status"] == "resolved"
        assert res.json()["resolved_at"] is not None

        # Ingest troubleshooting doc via text and file, query KB
        kb_ingest = await client.post(
            "/api/v1/knowledge/ingest",
            json={
                "source": "pg-runbook.md",
                "text": "When PostgreSQL connection refused occurs on port 5432, verify pg_hba.conf and max_connections.",
            },
            headers=headers,
        )
        assert kb_ingest.status_code == 200
        assert kb_ingest.json()["chunks_ingested"] >= 1

        kb_file = await client.post(
            "/api/v1/knowledge/ingest/file",
            files={"file": ("redis-guide.txt", io.BytesIO(b"Check Redis memory and persistence configuration."), "text/plain")},
            headers=headers,
        )
        assert kb_file.status_code == 200

        kb_q = await client.post(
            "/api/v1/knowledge/query",
            json={"query": "PostgreSQL connection refused 5432"},
            headers=headers,
        )
        assert kb_q.status_code == 200
        assert len(kb_q.json()["results"]) >= 1

        # Analyze incident with mocked Gemini verifying real log evidence + RAG context
        fake_gemini_payload = json.dumps({
            "incident_summary": "PostgreSQL connection refused on port 5432.",
            "probable_root_causes": [{
                "hypothesis": "PostgreSQL service unavailable or max_connections exhausted",
                "confidence": "high",
                "supporting_evidence": ["PostgreSQL connection refused at 10.0.0.1:5432"],
            }],
            "supporting_evidence": [
                "PostgreSQL connection refused at 10.0.0.1:5432",
                "PostgreSQL connection refused at 10.0.0.2:5432",
            ],
            "confidence": "high",
            "suggested_remediation": ["Check PostgreSQL process health and max_connections"],
            "investigation_steps": ["Inspect PostgreSQL logs"],
            "limitations": ["No host metrics attached"],
        })
        mock_response = MagicMock()
        mock_response.text = fake_gemini_payload
        mock_model = MagicMock()
        mock_model.generate_content.return_value = mock_response

        with patch.object(settings, "GEMINI_API_KEY", "test-fake-key"), \
             patch("google.generativeai.configure"), \
             patch("google.generativeai.GenerativeModel", return_value=mock_model):
            ai_resp = await client.post(f"/api/v1/incidents/{inc_id}/analyze", headers=headers)

        assert ai_resp.status_code == 200
        ai_data = ai_resp.json()
        assert ai_data["log_count_analyzed"] == 2
        assert "PostgreSQL connection refused" in ai_data["supporting_evidence"][0]
        # Verify RAG context was injected into the prompt sent to Gemini
        prompt_sent = mock_model.generate_content.call_args[0][0]
        assert "pg_hba.conf" in prompt_sent

        # Verify persisted ai_analysis is returned on GET /incidents/{id}
        inc_get = await client.get(f"/api/v1/incidents/{inc_id}", headers=headers)
        assert inc_get.status_code == 200
        assert inc_get.json()["ai_analysis"]["incident_summary"] == "PostgreSQL connection refused on port 5432."


class TestOutboxReliabilityAndWorker:
    """Tests for transactional outbox recovery, duplicate delivery, crash reclaim, and DLQ."""

    @pytest.mark.asyncio
    async def test_redis_down_at_ingestion_recovers_via_outbox_relay(self, commit_env):
        client, session_factory, fake_redis, engine = commit_env
        token, _ = await _register_login(client, "outbox@nexacloud.io")
        headers = {"Authorization": f"Bearer {token}"}

        org_id = (await client.post("/api/v1/organizations", json={"name": "Rel Org", "slug": "rel-org"}, headers=headers)).json()["id"]
        svc = (await client.post(f"/api/v1/organizations/{org_id}/services", json={"name": "Auth Svc", "slug": "auth-svc"}, headers=headers)).json()

        # Simulate Redis completely unavailable during ingestion
        fake_redis.fail_writes = True
        ingest = await client.post(
            "/api/v1/logs/ingest",
            json={"level": "critical", "message": "OOM killer terminated worker"},
            headers={"Authorization": f"Bearer {svc['api_key']}"},
        )
        assert ingest.status_code == 202

        # DB has LogEvent + PENDING OutboxEvent; Redis stream is empty
        async with session_factory() as db:
            outbox_rows = list((await db.execute(select(OutboxEvent))).scalars().all())
            assert len(outbox_rows) == 1
            assert outbox_rows[0].status == OutboxStatus.PENDING
            assert outbox_rows[0].attempts >= 1
            # Make next_retry_at due immediately for test
            outbox_rows[0].next_retry_at = datetime.now(timezone.utc) - timedelta(seconds=1)
            await db.commit()
        assert fake_redis.streams.get(STREAM_KEY, []) == []

        # Redis comes back online; worker starts and relays outbox -> processes stream
        fake_redis.fail_writes = False
        worker = LogStreamWorker("recovery-worker")
        worker._db_engine = engine
        worker._session_factory = session_factory
        await worker._ensure_consumer_group()
        relayed = await worker._relay_outbox_if_due(force=True)
        assert relayed == 1
        await worker._process_new_messages()

        async with session_factory() as db:
            outbox = (await db.execute(select(OutboxEvent))).scalar_one()
            log_ev = (await db.execute(select(LogEvent))).scalar_one()
            incidents = list((await db.execute(select(Incident))).scalars().all())
            assert outbox.status == OutboxStatus.PUBLISHED
            assert log_ev.processed is True
            assert len(incidents) == 1
            assert incidents[0].severity.value == "critical"

    @pytest.mark.asyncio
    async def test_duplicate_stream_delivery_is_idempotent(self, commit_env):
        client, session_factory, fake_redis, engine = commit_env
        token, _ = await _register_login(client, "idem@nexacloud.io")
        headers = {"Authorization": f"Bearer {token}"}

        org_id = (await client.post("/api/v1/organizations", json={"name": "Idem Org", "slug": "idem-org"}, headers=headers)).json()["id"]
        svc = (await client.post(f"/api/v1/organizations/{org_id}/services", json={"name": "Billing", "slug": "billing"}, headers=headers)).json()

        ingest = await client.post(
            "/api/v1/logs/ingest",
            json={"level": "error", "message": "Stripe webhook signature failure"},
            headers={"Authorization": f"Bearer {svc['api_key']}"},
        )
        log_id = ingest.json()["ids"][0]

        worker = LogStreamWorker("idem-worker")
        worker._db_engine = engine
        worker._session_factory = session_factory
        await worker._ensure_consumer_group()
        await worker._process_new_messages()

        # Resolve the incident, then simulate duplicate redelivery of the exact same log_id
        async with session_factory() as db:
            inc = (await db.execute(select(Incident))).scalar_one()
            inc.status = IncidentStatus.RESOLVED
            await db.commit()

        await worker._process_log_event(
            log_event_id=uuid.UUID(log_id),
            service_id=uuid.UUID(svc["id"]),
            level="error",
            message="Stripe webhook signature failure",
            source=None,
            trace_id=None,
        )

        async with session_factory() as db:
            incidents = list((await db.execute(select(Incident))).scalars().all())
            assert len(incidents) == 1  # did NOT create a second incident on redelivery

    @pytest.mark.asyncio
    async def test_worker_reclaims_crashed_pending_and_dead_letters_after_max_retries(self, commit_env):
        client, session_factory, fake_redis, engine = commit_env
        worker1 = LogStreamWorker("worker-1")
        worker2 = LogStreamWorker("worker-2")
        worker1._db_engine = engine
        worker1._session_factory = session_factory
        worker2._db_engine = engine
        worker2._session_factory = session_factory
        await worker1._ensure_consumer_group()

        # Enqueue malformed message -> dead-lettered immediately
        await fake_redis.xadd(STREAM_KEY, {"log_event_id": "bad", "service_id": "bad"})
        await worker1._process_new_messages()
        assert len(fake_redis.streams.get(DEAD_LETTER_KEY, [])) == 1
        assert fake_redis.groups[(STREAM_KEY, "nexacloud-workers")]["pending"] == {}

        # Simulate worker-1 crashing with an un-ACK'd pending message idle > 30s
        msg_id = await fake_redis.xadd(STREAM_KEY, {
            "log_event_id": str(uuid.uuid4()),
            "service_id": str(uuid.uuid4()),
            "level": "info",
            "message": "orphan log",
        })
        await fake_redis.xreadgroup("nexacloud-workers", "worker-1", {STREAM_KEY: ">"}, count=10)
        fake_redis.groups[(STREAM_KEY, "nexacloud-workers")]["pending"][msg_id]["idle_ms"] = 60_000

        # Worker-2 reclaims and processes it
        await worker2._reclaim_pending()
        assert fake_redis.groups[(STREAM_KEY, "nexacloud-workers")]["pending"] == {}

        # Graceful shutdown stops loop cleanly
        await worker2.stop()
        assert worker2._running is False


class TestSecurityAudit:
    """Authentication, authorization, RBAC, tenant isolation, token lifecycle, and upload safety."""

    @pytest.mark.asyncio
    async def test_cross_tenant_isolation_and_rbac(self, commit_env):
        client, session_factory, _fake_redis, _engine = commit_env
        token_a, _ = await _register_login(client, "alice_sec@nexacloud.io", "Alice")
        token_b, _ = await _register_login(client, "bob_sec@nexacloud.io", "Bob")
        headers_a = {"Authorization": f"Bearer {token_a}"}
        headers_b = {"Authorization": f"Bearer {token_b}"}

        # Alice creates Org A + Service A + Incident
        org_a = (await client.post("/api/v1/organizations", json={"name": "Org A", "slug": "org-a"}, headers=headers_a)).json()
        svc_a = (await client.post(f"/api/v1/organizations/{org_a['id']}/services", json={"name": "Svc A", "slug": "svc-a"}, headers=headers_a)).json()

        async with session_factory() as db:
            inc = Incident(
                id=uuid.uuid4(),
                service_id=uuid.UUID(svc_a["id"]),
                title="Secret outage",
            )
            db.add(inc)
            await db.commit()
            inc_id = str(inc.id)

        # Unauthenticated requests must fail
        assert (await client.get(f"/api/v1/logs?service_id={svc_a['id']}")).status_code == 403
        assert (await client.get(f"/api/v1/incidents?service_id={svc_a['id']}")).status_code == 403
        assert (await client.post(f"/api/v1/incidents/{inc_id}/analyze")).status_code == 403
        assert (await client.get("/api/v1/knowledge/status")).status_code == 403

        # Cross-tenant Bob (not in Org A) must get 403 on all Org A resources
        assert (await client.get(f"/api/v1/organizations/{org_a['id']}", headers=headers_b)).status_code == 403
        assert (await client.get(f"/api/v1/organizations/{org_a['id']}/services", headers=headers_b)).status_code == 403
        assert (await client.post(f"/api/v1/organizations/{org_a['id']}/services", json={"name": "X", "slug": "x"}, headers=headers_b)).status_code == 403
        assert (await client.post(f"/api/v1/organizations/{org_a['id']}/services/{svc_a['id']}/rotate-key", headers=headers_b)).status_code == 403
        assert (await client.get(f"/api/v1/logs?service_id={svc_a['id']}", headers=headers_b)).status_code == 403
        assert (await client.get(f"/api/v1/incidents?service_id={svc_a['id']}", headers=headers_b)).status_code == 403
        assert (await client.get(f"/api/v1/incidents/{inc_id}", headers=headers_b)).status_code == 403
        assert (await client.patch(f"/api/v1/incidents/{inc_id}", json={"status": "resolved"}, headers=headers_b)).status_code == 403
        assert (await client.post(f"/api/v1/incidents/{inc_id}/analyze", headers=headers_b)).status_code == 403

        # Add Bob as VIEWER in Org A -> can read, CANNOT mutate or analyze
        async with session_factory() as db:
            bob_user = (await db.execute(select(User).where(User.email == "bob_sec@nexacloud.io"))).scalar_one()
            db.add(OrganizationMember(organization_id=uuid.UUID(org_a["id"]), user_id=bob_user.id, role=OrgRole.VIEWER))
            await db.commit()

        assert (await client.get(f"/api/v1/logs?service_id={svc_a['id']}", headers=headers_b)).status_code == 200
        assert (await client.get(f"/api/v1/incidents/{inc_id}", headers=headers_b)).status_code == 200
        assert (await client.post(f"/api/v1/organizations/{org_a['id']}/services", json={"name": "Y", "slug": "y"}, headers=headers_b)).status_code == 403
        assert (await client.post(f"/api/v1/organizations/{org_a['id']}/services/{svc_a['id']}/rotate-key", headers=headers_b)).status_code == 403
        assert (await client.patch(f"/api/v1/incidents/{inc_id}", json={"status": "resolved"}, headers=headers_b)).status_code == 403
        assert (await client.post(f"/api/v1/incidents/{inc_id}/analyze", headers=headers_b)).status_code == 403

    @pytest.mark.asyncio
    async def test_refresh_reuse_detection_and_logout_revokes_access_token(self, commit_env):
        client, _sf, _fr, _eng = commit_env
        access, refresh = await _register_login(client, "tokens@nexacloud.io")

        # Rotate once -> valid
        rot1 = await client.post("/api/v1/auth/refresh", json={"refresh_token": refresh})
        assert rot1.status_code == 200
        new_refresh = rot1.json()["refresh_token"]
        new_access = rot1.json()["access_token"]

        # Reuse OLD refresh token -> 401 AND revokes new_refresh too
        reuse = await client.post("/api/v1/auth/refresh", json={"refresh_token": refresh})
        assert reuse.status_code == 401
        post_reuse = await client.post("/api/v1/auth/refresh", json={"refresh_token": new_refresh})
        assert post_reuse.status_code == 401

        # Logout with access token revokes that access token immediately
        me_before = await client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {new_access}"})
        assert me_before.status_code == 200

        logout_resp = await client.post(
            "/api/v1/auth/logout",
            json={"refresh_token": new_refresh},
            headers={"Authorization": f"Bearer {new_access}"},
        )
        assert logout_resp.status_code == 204

        me_after = await client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {new_access}"})
        assert me_after.status_code == 401

    @pytest.mark.asyncio
    async def test_file_upload_validation_and_rate_limiting(self, commit_env):
        client, _sf, fake_redis, _eng = commit_env
        token, _ = await _register_login(client, "upload@nexacloud.io")
        headers = {"Authorization": f"Bearer {token}"}

        # Unsupported extension
        bad_ext = await client.post(
            "/api/v1/knowledge/ingest/file",
            files={"file": ("exploit.sh", io.BytesIO(b"rm -rf /"), "text/plain")},
            headers=headers,
        )
        assert bad_ext.status_code == 400

        # Oversized upload
        with patch.object(settings, "MAX_UPLOAD_BYTES", 64):
            too_big = await client.post(
                "/api/v1/knowledge/ingest/file",
                files={"file": ("big.txt", io.BytesIO(b"A" * 100), "text/plain")},
                headers=headers,
            )
            assert too_big.status_code == 413

        # Rate limit enforcement
        reset_in_memory_rate_limits()
        fake_redis.counters.clear()
        with patch.object(settings, "RATE_LIMIT_AUTH_PER_MINUTE", 2):
            # Re-check via direct dependency or login loop
            from app.core.rate_limit import rate_limit
            from starlette.requests import Request
            dep = rate_limit("test_scope", 2, 60)
            req = Request({"type": "http", "client": ("10.1.2.3", 1234), "headers": []})
            await dep(req)
            await dep(req)
            with pytest.raises(Exception) as exc_info:
                await dep(req)
            assert exc_info.value.status_code == 429

    def test_production_rejects_default_jwt_secret(self):
        with pytest.raises(ValueError, match="JWT_SECRET_KEY"):
            Settings(APP_ENV="production", JWT_SECRET_KEY="CHANGE_ME_in_production_min_32_chars")

    @pytest.mark.asyncio
    async def test_readiness_endpoint_reports_db_and_redis(self, commit_env):
        client, _sf, fake_redis, _eng = commit_env
        r_ok = await client.get("/api/v1/health/ready")
        assert r_ok.status_code == 200
        assert r_ok.json()["status"] == "ready"
        assert r_ok.json()["checks"] == {"api": "ok", "database": "ok", "redis": "ok"}

        fake_redis.fail_writes = True
        r_deg = await client.get("/api/v1/health/ready")
        assert r_deg.status_code == 200
        assert r_deg.json()["status"] == "degraded"
        assert r_deg.json()["checks"]["redis"] == "unavailable"


class TestChromaVectorAdapter:
    """Verify ChromaBackend handles empty collections and cosine distance scoring."""

    def test_chroma_backend_empty_and_query_scoring(self):
        from app.ai.knowledge_base import ChromaBackend, DocumentChunk

        fake_collection = MagicMock()
        fake_collection.count.return_value = 0

        backend = ChromaBackend()
        backend._client = MagicMock()
        backend._collection = fake_collection

        # Empty collection must return [] without querying with n_results=0
        assert backend.query("anything", top_k=5) == []
        fake_collection.query.assert_not_called()

        # Non-empty collection converts cosine distance -> similarity score
        fake_collection.count.return_value = 2
        fake_collection.query.return_value = {
            "documents": [["Restart PostgreSQL", "Increase pool"]],
            "metadatas": [[{"source": "pg.md", "chunk_index": 0}, {"source": "pg.md", "chunk_index": 1}]],
            "distances": [[0.2, 0.8]],
        }
        chunks = [DocumentChunk("Restart PostgreSQL", "pg.md", 0, "d1")]
        assert backend.ingest_chunks(chunks) == 1
        results = backend.query("postgres down", top_k=5)
        assert len(results) == 2
        assert results[0].score == pytest.approx(0.9)
        assert results[1].score == pytest.approx(0.6)
