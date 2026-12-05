from datetime import datetime, timedelta, timezone

import httpx
import jwt
import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app import auth
from app.database import Base, get_db
from app.main import app
from app.model_client import MovieModelClient

client = TestClient(app)
TEST_SECRET = "local-test-secret-for-moviematch-sso-32chars"


@pytest.fixture(autouse=True)
def isolated_database():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    TestingSessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    Base.metadata.create_all(bind=engine)

    def override_get_db():
        with TestingSessionLocal() as db:
            yield db

    app.dependency_overrides[get_db] = override_get_db
    yield
    app.dependency_overrides.pop(get_db, None)
    Base.metadata.drop_all(bind=engine)
    engine.dispose()


def _make_token(
    audience: str = "project-four-api",
    expired: bool = False,
    secret: str = TEST_SECRET,
) -> str:
    now = datetime.now(timezone.utc)
    exp = now - timedelta(minutes=5) if expired else now + timedelta(minutes=30)
    return jwt.encode(
        {
            "sub": "42",
            "email": "student@example.com",
            "aud": audience,
            "iat": now,
            "exp": exp,
            "is_owner": False,
        },
        secret,
        algorithm="HS256",
    )


def test_public_config_endpoint():
    response = client.get("/api/config")
    assert response.status_code == 200
    data = response.json()
    assert data["app_name"] == "MovieMatch"
    assert "idp_api_url" in data
    assert "client_id" in data


def test_protected_endpoints_require_auth():
    assert client.get("/api/profile").status_code == 401
    assert client.get("/api/movies?q=Toy").status_code == 401
    assert client.get("/api/movies/1/similar").status_code == 401


def test_invalid_cookie_is_treated_as_guest(monkeypatch):
    async def reject(token):
        raise HTTPException(status_code=401)

    monkeypatch.setattr(auth, "verify_token", reject)
    response = client.get("/for-you", headers={"Cookie": f"{auth.AUTH_COOKIE_NAME}=invalid"}, follow_redirects=False)
    assert response.status_code == 303
    assert "login_required" in response.headers["location"]


def test_sso_outage_preserves_cookie_and_public_pages(monkeypatch):
    async def unavailable(token):
        raise HTTPException(status_code=503, detail="Identity timeout")

    async def metadata(self):
        return None

    monkeypatch.setattr(auth, "verify_token", unavailable)
    monkeypatch.setattr(MovieModelClient, "metadata", metadata)
    headers = {"Cookie": f"{auth.AUTH_COOKIE_NAME}=existing"}
    response = client.get("/for-you", headers=headers, follow_redirects=False)
    assert response.status_code == 503
    assert "Identity SSO tạm thời chưa sẵn sàng" in response.text
    assert "set-cookie" not in response.headers
    assert "location" not in response.headers
    for path in ("/", "/about"):
        public = client.get(path, headers=headers)
        assert public.status_code == 200
        assert "Identity SSO tạm thời chưa sẵn sàng" in public.text


def test_profile_accepts_valid_local_jwt(monkeypatch):
    monkeypatch.setenv("VERIFY_TOKENS_WITH_IDENTITY", "false")
    monkeypatch.setenv("JWT_SECRET", TEST_SECRET)
    monkeypatch.setenv("CLIENT_ID", "project-four-api")

    token = _make_token()
    response = client.get("/api/profile", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 200
    assert response.json()["email"] == "student@example.com"


def test_profile_rejects_wrong_audience(monkeypatch):
    monkeypatch.setenv("VERIFY_TOKENS_WITH_IDENTITY", "false")
    monkeypatch.setenv("JWT_SECRET", TEST_SECRET)
    monkeypatch.setenv("CLIENT_ID", "project-four-api")

    token = _make_token(audience="project-three-api")
    response = client.get("/api/profile", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 401


def test_profile_rejects_expired_token(monkeypatch):
    monkeypatch.setenv("VERIFY_TOKENS_WITH_IDENTITY", "false")
    monkeypatch.setenv("JWT_SECRET", TEST_SECRET)
    monkeypatch.setenv("CLIENT_ID", "project-four-api")

    token = _make_token(expired=True)
    response = client.get("/api/profile", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 401


def test_profile_rejects_invalid_signature(monkeypatch):
    monkeypatch.setenv("VERIFY_TOKENS_WITH_IDENTITY", "false")
    monkeypatch.setenv("JWT_SECRET", TEST_SECRET)
    monkeypatch.setenv("CLIENT_ID", "project-four-api")

    token = _make_token(secret="wrong-secret-key-for-moviematch-sso-32ch")
    response = client.get("/api/profile", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 401


def test_verify_with_identity_me_success(monkeypatch):
    auth._REMOTE_USER_CACHE.clear()
    monkeypatch.setenv("VERIFY_TOKENS_WITH_IDENTITY", "true")
    monkeypatch.setenv("CLIENT_ID", "project-four-api")
    monkeypatch.setenv("IDENTITY_VERIFICATION_CACHE_SECONDS", "0")

    async def mock_get(self, url, **kwargs):
        return httpx.Response(
            200,
            json={"id": 42, "email": "sso@example.com", "is_owner": True},
            request=httpx.Request("GET", url),
        )

    monkeypatch.setattr(httpx.AsyncClient, "get", mock_get)

    token = _make_token()
    response = client.get("/api/profile", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 200
    assert response.json()["email"] == "sso@example.com"
    assert response.json()["is_owner"] is True


def test_verify_with_identity_me_non_json_returns_503(monkeypatch):
    auth._REMOTE_USER_CACHE.clear()
    monkeypatch.setenv("VERIFY_TOKENS_WITH_IDENTITY", "true")
    monkeypatch.setenv("CLIENT_ID", "project-four-api")
    monkeypatch.setenv("IDENTITY_VERIFICATION_CACHE_SECONDS", "0")

    async def mock_get(self, url, **kwargs):
        return httpx.Response(
            200,
            text="<html>Service waking up</html>",
            headers={"content-type": "text/html"},
            request=httpx.Request("GET", url),
        )

    monkeypatch.setattr(httpx.AsyncClient, "get", mock_get)

    token = _make_token()
    response = client.get("/api/profile", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 503


def test_verify_with_identity_me_timeout_returns_503(monkeypatch):
    auth._REMOTE_USER_CACHE.clear()
    monkeypatch.setenv("VERIFY_TOKENS_WITH_IDENTITY", "true")
    monkeypatch.setenv("CLIENT_ID", "project-four-api")

    async def mock_get(self, url, **kwargs):
        raise httpx.ReadTimeout("Timed out", request=httpx.Request("GET", url))

    monkeypatch.setattr(httpx.AsyncClient, "get", mock_get)

    token = _make_token()
    response = client.get("/api/profile", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 503


def test_login_non_json_and_timeout_return_503(monkeypatch):
    async def mock_post_html(self, url, **kwargs):
        return httpx.Response(
            502,
            text="<html>Bad Gateway</html>",
            headers={"content-type": "text/html"},
            request=httpx.Request("POST", url),
        )

    monkeypatch.setattr(httpx.AsyncClient, "post", mock_post_html)
    res_html = client.post(
        "/auth/login",
        data={"email": "a@example.com", "password": "password123"},
    )
    assert res_html.status_code == 503

    async def mock_post_timeout(self, url, **kwargs):
        raise httpx.ReadTimeout("Timed out", request=httpx.Request("POST", url))

    monkeypatch.setattr(httpx.AsyncClient, "post", mock_post_timeout)
    res_timeout = client.post(
        "/auth/login",
        data={"email": "a@example.com", "password": "password123"},
    )
    assert res_timeout.status_code == 503


def test_home_ignores_arbitrary_auth_error():
    res_custom = client.get("/?auth_error=Injected+Message")
    assert res_custom.status_code == 200
    assert "Injected Message" not in res_custom.text

    res_known = client.get("/?auth_error=login_required")
    assert res_known.status_code == 200
    assert "Vui lòng đăng nhập bằng Identity SSO để tiếp tục." in res_known.text
