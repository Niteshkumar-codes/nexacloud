"""
Auth endpoint integration tests.
"""
import pytest


class TestHealthEndpoints:
    """Existing health tests re-validated with async client."""

    @pytest.mark.asyncio
    async def test_health_returns_200(self, client):
        response = await client.get("/api/v1/health")
        assert response.status_code == 200

    @pytest.mark.asyncio
    async def test_health_response_shape(self, client):
        body = (await client.get("/api/v1/health")).json()
        assert "status" in body
        assert "version" in body
        assert "environment" in body

    @pytest.mark.asyncio
    async def test_readiness_returns_200(self, client):
        response = await client.get("/api/v1/health/ready")
        assert response.status_code == 200


class TestAuthRegisterLogin:
    """Full register → login → /me flow."""

    @pytest.mark.asyncio
    async def test_register_success(self, client):
        resp = await client.post("/api/v1/auth/register", json={
            "email": "alice@example.com",
            "full_name": "Alice Smith",
            "password": "SecurePass1",
        })
        assert resp.status_code == 201
        body = resp.json()
        assert body["email"] == "alice@example.com"
        assert "hashed_password" not in body
        assert "id" in body

    @pytest.mark.asyncio
    async def test_register_duplicate_email_409(self, client):
        payload = {"email": "bob@example.com", "full_name": "Bob", "password": "SecurePass1"}
        await client.post("/api/v1/auth/register", json=payload)
        resp = await client.post("/api/v1/auth/register", json=payload)
        assert resp.status_code == 409

    @pytest.mark.asyncio
    async def test_register_weak_password_422(self, client):
        resp = await client.post("/api/v1/auth/register", json={
            "email": "weak@example.com",
            "full_name": "Weak User",
            "password": "tooshort",
        })
        assert resp.status_code == 422

    @pytest.mark.asyncio
    async def test_login_success(self, client):
        # Register first
        await client.post("/api/v1/auth/register", json={
            "email": "carol@example.com",
            "full_name": "Carol",
            "password": "SecurePass1",
        })
        resp = await client.post("/api/v1/auth/login", json={
            "email": "carol@example.com",
            "password": "SecurePass1",
        })
        assert resp.status_code == 200
        body = resp.json()
        assert "access_token" in body
        assert "refresh_token" in body
        assert body["token_type"] == "bearer"

    @pytest.mark.asyncio
    async def test_login_wrong_password_401(self, client):
        await client.post("/api/v1/auth/register", json={
            "email": "dave@example.com",
            "full_name": "Dave",
            "password": "SecurePass1",
        })
        resp = await client.post("/api/v1/auth/login", json={
            "email": "dave@example.com",
            "password": "WrongPass1",
        })
        assert resp.status_code == 401

    @pytest.mark.asyncio
    async def test_me_endpoint(self, client):
        # Register and login
        await client.post("/api/v1/auth/register", json={
            "email": "eve@example.com",
            "full_name": "Eve",
            "password": "SecurePass1",
        })
        login_resp = await client.post("/api/v1/auth/login", json={
            "email": "eve@example.com",
            "password": "SecurePass1",
        })
        token = login_resp.json()["access_token"]

        me_resp = await client.get(
            "/api/v1/auth/me",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert me_resp.status_code == 200
        assert me_resp.json()["email"] == "eve@example.com"

    @pytest.mark.asyncio
    async def test_me_no_token_403(self, client):
        resp = await client.get("/api/v1/auth/me")
        assert resp.status_code == 403

    @pytest.mark.asyncio
    async def test_token_refresh(self, client):
        await client.post("/api/v1/auth/register", json={
            "email": "frank@example.com",
            "full_name": "Frank",
            "password": "SecurePass1",
        })
        login_resp = await client.post("/api/v1/auth/login", json={
            "email": "frank@example.com",
            "password": "SecurePass1",
        })
        refresh_token = login_resp.json()["refresh_token"]
        resp = await client.post("/api/v1/auth/refresh", json={"refresh_token": refresh_token})
        assert resp.status_code == 200
        assert "access_token" in resp.json()


class TestOrganizationEndpoints:
    """Organization CRUD."""

    async def _register_and_login(self, client, email="org_user@example.com"):
        await client.post("/api/v1/auth/register", json={
            "email": email, "full_name": "Org User", "password": "SecurePass1"
        })
        login = await client.post("/api/v1/auth/login", json={
            "email": email, "password": "SecurePass1"
        })
        return login.json()["access_token"]

    @pytest.mark.asyncio
    async def test_create_org(self, client):
        token = await self._register_and_login(client, "org1@example.com")
        resp = await client.post(
            "/api/v1/organizations",
            json={"name": "Acme Corp", "slug": "acme-corp"},
            headers={"Authorization": f"Bearer {token}"},
        )
        assert resp.status_code == 201
        assert resp.json()["slug"] == "acme-corp"

    @pytest.mark.asyncio
    async def test_list_orgs(self, client):
        token = await self._register_and_login(client, "org2@example.com")
        await client.post(
            "/api/v1/organizations",
            json={"name": "Beta Inc", "slug": "beta-inc"},
            headers={"Authorization": f"Bearer {token}"},
        )
        resp = await client.get(
            "/api/v1/organizations",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert resp.status_code == 200
        assert len(resp.json()) >= 1

    @pytest.mark.asyncio
    async def test_create_service(self, client):
        token = await self._register_and_login(client, "org3@example.com")
        org_resp = await client.post(
            "/api/v1/organizations",
            json={"name": "Gamma Ltd", "slug": "gamma-ltd"},
            headers={"Authorization": f"Bearer {token}"},
        )
        org_id = org_resp.json()["id"]

        svc_resp = await client.post(
            f"/api/v1/organizations/{org_id}/services",
            json={"name": "API Gateway", "slug": "api-gateway"},
            headers={"Authorization": f"Bearer {token}"},
        )
        assert svc_resp.status_code == 201
        body = svc_resp.json()
        assert "api_key" in body
        assert body["api_key"].startswith("nxc_")
        # Key must not appear in subsequent list calls
        list_resp = await client.get(
            f"/api/v1/organizations/{org_id}/services",
            headers={"Authorization": f"Bearer {token}"},
        )
        for svc in list_resp.json():
            assert "api_key" not in svc


class TestLogIngestion:
    """Log ingestion via API key."""

    async def _get_service_api_key(self, client):
        # Register user, create org, create service
        await client.post("/api/v1/auth/register", json={
            "email": "logger@example.com", "full_name": "Logger", "password": "SecurePass1"
        })
        login = await client.post("/api/v1/auth/login", json={
            "email": "logger@example.com", "password": "SecurePass1"
        })
        token = login.json()["access_token"]
        org = await client.post(
            "/api/v1/organizations",
            json={"name": "Log Org", "slug": "log-org"},
            headers={"Authorization": f"Bearer {token}"},
        )
        org_id = org.json()["id"]
        svc = await client.post(
            f"/api/v1/organizations/{org_id}/services",
            json={"name": "My Service", "slug": "my-service"},
            headers={"Authorization": f"Bearer {token}"},
        )
        return svc.json()["api_key"]

    @pytest.mark.asyncio
    async def test_ingest_single_log(self, client):
        api_key = await self._get_service_api_key(client)
        resp = await client.post(
            "/api/v1/logs/ingest",
            json={"level": "error", "message": "Database connection failed"},
            headers={"Authorization": f"Bearer {api_key}"},
        )
        assert resp.status_code == 202
        assert resp.json()["accepted"] == 1

    @pytest.mark.asyncio
    async def test_ingest_batch(self, client):
        api_key = await self._get_service_api_key(client)
        resp = await client.post(
            "/api/v1/logs/ingest/batch",
            json={"logs": [
                {"level": "info", "message": "Service started"},
                {"level": "warning", "message": "High memory usage"},
                {"level": "error", "message": "Request timeout"},
            ]},
            headers={"Authorization": f"Bearer {api_key}"},
        )
        assert resp.status_code == 202
        assert resp.json()["accepted"] == 3

    @pytest.mark.asyncio
    async def test_ingest_invalid_api_key_401(self, client):
        resp = await client.post(
            "/api/v1/logs/ingest",
            json={"level": "info", "message": "test"},
            headers={"Authorization": "Bearer nxc_invalid_key_here"},
        )
        assert resp.status_code == 401
