"""
Phase 0 — Health endpoint tests.

Run with:  pytest tests/ -v
"""
import pytest
from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


class TestHealthEndpoint:
    """Tests for GET /api/v1/health"""

    def test_health_returns_200(self):
        response = client.get("/api/v1/health")
        assert response.status_code == 200

    def test_health_response_shape(self):
        response = client.get("/api/v1/health")
        body = response.json()
        assert "status" in body
        assert "version" in body
        assert "environment" in body
        assert "timestamp" in body
        assert "uptime_seconds" in body

    def test_health_status_is_healthy(self):
        response = client.get("/api/v1/health")
        assert response.json()["status"] == "healthy"

    def test_health_version_matches(self):
        response = client.get("/api/v1/health")
        assert response.json()["version"] == "0.1.0"


class TestReadinessEndpoint:
    """Tests for GET /api/v1/health/ready"""

    def test_readiness_returns_200(self):
        response = client.get("/api/v1/health/ready")
        assert response.status_code == 200

    def test_readiness_status_is_ready(self):
        response = client.get("/api/v1/health/ready")
        assert response.json()["status"] == "ready"

    def test_readiness_has_checks_dict(self):
        response = client.get("/api/v1/health/ready")
        body = response.json()
        assert "checks" in body
        assert isinstance(body["checks"], dict)
        assert body["checks"]["api"] == "ok"


class TestOpenAPIDocumentation:
    """Verify that auto-generated docs are reachable."""

    def test_openapi_schema_accessible(self):
        response = client.get("/openapi.json")
        assert response.status_code == 200

    def test_swagger_ui_accessible(self):
        response = client.get("/docs")
        assert response.status_code == 200
