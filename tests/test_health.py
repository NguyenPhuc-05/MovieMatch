from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_docs_available():
    response = client.get("/docs")
    assert response.status_code == 200


def test_home_shows_sso_login_when_unauthenticated():
    response = client.get("/")
    assert response.status_code == 200
    assert "Identity SSO" in response.text
