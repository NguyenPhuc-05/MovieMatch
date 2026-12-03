from datetime import datetime, timedelta, timezone

import jwt
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.auth import AUTH_COOKIE_NAME
from app.database import Base, get_db
from app.main import app
from app.models import Movie, MovieSimilarity

TEST_SECRET = "local-test-secret-for-moviematch-sso-32chars"


def _make_token() -> str:
    now = datetime.now(timezone.utc)
    return jwt.encode(
        {
            "sub": "42",
            "email": "student@example.com",
            "aud": "project-four-api",
            "iat": now,
            "exp": now + timedelta(minutes=30),
            "is_owner": False,
        },
        TEST_SECRET,
        algorithm="HS256",
    )


@pytest.fixture()
def db_client(monkeypatch):
    monkeypatch.setenv("VERIFY_TOKENS_WITH_IDENTITY", "false")
    monkeypatch.setenv("JWT_SECRET", TEST_SECRET)
    monkeypatch.setenv("CLIENT_ID", "project-four-api")

    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    TestingSessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    Base.metadata.create_all(bind=engine)

    with TestingSessionLocal() as session:
        session.add_all(
            [
                Movie(
                    movie_id=1,
                    title="Toy Story (1995)",
                    genres="Adventure|Animation|Children|Comedy|Fantasy",
                    average_rating=3.92,
                    rating_count=215,
                ),
                Movie(
                    movie_id=2571,
                    title="Matrix, The (1999)",
                    genres="Action|Sci-Fi|Thriller",
                    average_rating=4.19,
                    rating_count=278,
                ),
                Movie(
                    movie_id=79132,
                    title="Inception (2010)",
                    genres="Action|Crime|Drama|Mystery|Sci-Fi|Thriller|IMAX",
                    average_rating=4.07,
                    rating_count=143,
                ),
            ]
        )
        session.add(
            MovieSimilarity(
                movie_id=2571,
                similar_movie_id=79132,
                similarity=0.4512,
                common_raters=85,
                rank=1,
            )
        )
        session.commit()

    def override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    try:
        yield TestClient(app)
    finally:
        app.dependency_overrides.clear()
        Base.metadata.drop_all(bind=engine)
        engine.dispose()


def test_multi_keyword_search_matches_inverted_title(db_client):
    token = _make_token()
    api_res = db_client.get(
        "/api/movies?q=The+Matrix",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert api_res.status_code == 200
    titles = [item["title"] for item in api_res.json()]
    assert "Matrix, The (1999)" in titles

    db_client.cookies.set(AUTH_COOKIE_NAME, token)
    home_res = db_client.get("/?q=The+Matrix")
    assert home_res.status_code == 200
    assert "Matrix, The (1999)" in home_res.text


def test_recommendations_api_and_page(db_client):
    token = _make_token()
    api_res = db_client.get(
        "/api/movies/2571/similar",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert api_res.status_code == 200
    payload = api_res.json()
    assert payload["movie"]["title"] == "Matrix, The (1999)"
    assert len(payload["recommendations"]) == 1
    assert payload["recommendations"][0]["title"] == "Inception (2010)"

    db_client.cookies.set(AUTH_COOKIE_NAME, token)
    page_res = db_client.get("/recommendations/2571")
    assert page_res.status_code == 200
    assert "Inception (2010)" in page_res.text


def test_nonexistent_movie_returns_404(db_client):
    token = _make_token()
    api_res = db_client.get(
        "/api/movies/999999/similar",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert api_res.status_code == 404

    db_client.cookies.set(AUTH_COOKIE_NAME, token)
    page_res = db_client.get("/recommendations/999999")
    assert page_res.status_code == 404
