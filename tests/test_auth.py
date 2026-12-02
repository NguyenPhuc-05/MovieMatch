from datetime import datetime, timedelta, timezone

import jwt
from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)
TEST_SECRET = "local-test-secret-for-moviematch-sso-32chars"


def _make_token(audience: str = "project-four-api", expired: bool = False) -> str:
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
        TEST_SECRET,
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
