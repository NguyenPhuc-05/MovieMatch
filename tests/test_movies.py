from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import jwt
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.auth import AUTH_COOKIE_NAME
from app.database import Base, get_db
from app.main import app
from app.model_client import get_model_client
from app.model_client import ModelServiceError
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

    class FakeModelClient:
        url = "https://model.example.test"

        def status_snapshot(self):
            return {"status": "up", "url_host": "model.example.test"}

        async def search(self, query, limit=20):
            values = [
                {"movie_id": 1, "title": "Toy Story (1995)", "genres": "Adventure|Animation", "average_rating": 3.92, "rating_count": 215},
                {"movie_id": 2571, "title": "Matrix, The (1999)", "genres": "Action|Sci-Fi|Thriller", "average_rating": 4.19, "rating_count": 278},
                {"movie_id": 79132, "title": "Inception (2010)", "genres": "Action|Sci-Fi|Thriller", "average_rating": 4.07, "rating_count": 143},
            ]
            tokens = query.lower().split()
            return [item for item in values if all(token in item["title"].lower() for token in tokens)][:limit]

        async def popular(self, limit=20, genre=None):
            values = await self.search("", limit)
            if genre:
                values = [item for item in values if genre.lower() in item["genres"].lower()]
            return values

        async def similar(self, movie_id, limit=20):
            if movie_id != 2571:
                from app.model_client import ModelServiceError
                raise ModelServiceError("Không tìm thấy phim", status_code=404)
            return {
                "movie": {"movie_id": 2571, "title": "Matrix, The (1999)", "genres": "Action|Sci-Fi|Thriller", "average_rating": 4.19, "rating_count": 278},
                "items": [{"movie_id": 79132, "title": "Inception (2010)", "genres": "Action|Sci-Fi|Thriller", "average_rating": 4.07, "rating_count": 143, "similarity": 0.4512, "common_raters": 85, "rank": 1}],
            }

        async def movie(self, movie_id):
            found = await self.search(str(movie_id), 1)
            return found[0] if found else {"movie_id": movie_id, "title": f"Movie #{movie_id}", "genres": "", "average_rating": 0, "rating_count": 0}

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_model_client] = lambda: FakeModelClient()
    try:
        yield TestClient(app)
    finally:
        app.dependency_overrides.clear()
        Base.metadata.drop_all(bind=engine)
        engine.dispose()


def test_ready_checks_catalog_through_model_api(db_client):
    response = db_client.get("/ready")
    assert response.status_code == 200
    assert response.json()["model_api"] == "connected"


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
    home_res = db_client.get("/discover?q=The+Matrix")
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


def test_user_rating_watchlist_and_profile_are_persistent(db_client):
    token = _make_token()
    db_client.cookies.set(AUTH_COOKIE_NAME, token)

    assert db_client.post(
        "/ratings/2571",
        data={"rating": 5, "next_url": "/profile"},
        follow_redirects=False,
    ).status_code == 303
    assert db_client.post(
        "/watchlist/79132",
        data={"next_url": "/profile"},
        follow_redirects=False,
    ).status_code == 303

    profile = db_client.get("/api/profile")
    assert profile.status_code == 200
    assert profile.json()["rating_count"] == 1
    assert profile.json()["watchlist_count"] == 1
def test_for_you_excludes_low_ratings_and_interactions_beyond_seed_limit(db_client, monkeypatch):
    import importlib
    main = importlib.import_module("app.main")
    ratings = [SimpleNamespace(movie_id=i, rating=5) for i in range(1, 22)]
    ratings.append(SimpleNamespace(movie_id=100, rating=1))
    calls = []

    async def personalized(seeds, limit, *, exclude_ids):
        calls.append((seeds, exclude_ids))
        return []

    monkeypatch.setattr(main, "get_ratings", lambda *args: ratings)
    monkeypatch.setattr(main, "watchlist_ids", lambda *args: [200])
    monkeypatch.setattr(main.app.dependency_overrides[get_model_client]().__class__,
                        "personalized", staticmethod(personalized), raising=False)
    response = db_client.get("/for-you", headers={"Authorization": f"Bearer {_make_token()}"})
    assert response.status_code == 200
    seeds, exclusions = calls[0]
    assert [seed["movie_id"] for seed in seeds] == list(range(1, 21))
    assert exclusions == [*range(1, 22), 100, 200]
@pytest.mark.parametrize("backend_status,expected", [(404, 404), (502, 503)])
def test_catalog_errors_do_not_write_rating_or_watchlist(db_client, monkeypatch, backend_status, expected):
    async def movie(self, movie_id):
        raise ModelServiceError("catalog unavailable", status_code=backend_status)

    model_class = app.dependency_overrides[get_model_client]().__class__
    monkeypatch.setattr(model_class, "movie", movie)
    headers = {"Authorization": f"Bearer {_make_token()}"}
    assert db_client.post("/ratings/999", headers=headers, data={"rating": 4}).status_code == expected
    assert db_client.post("/watchlist/999", headers=headers).status_code == expected
    profile = db_client.get("/api/profile", headers=headers).json()
    assert profile["rating_count"] == profile["watchlist_count"] == 0


def test_watchlist_can_remove_when_model_is_down(db_client, monkeypatch):
    headers = {"Authorization": f"Bearer {_make_token()}"}
    assert db_client.post("/watchlist/79132", headers=headers, follow_redirects=False).status_code == 303

    async def unavailable(self, movie_id):
        raise ModelServiceError("model down")

    model_class = app.dependency_overrides[get_model_client]().__class__
    monkeypatch.setattr(model_class, "movie", unavailable)
    assert db_client.post("/watchlist/79132", headers=headers, follow_redirects=False).status_code == 303
    assert db_client.get("/api/profile", headers=headers).json()["watchlist_count"] == 0
def test_screening_room_filters_by_mood_and_requires_login(db_client):
    assert db_client.get("/screening", follow_redirects=False).status_code == 303
    headers = {"Authorization": f"Bearer {_make_token()}"}
    result = db_client.get("/screening?mood=future", headers=headers)
    assert result.status_code == 200
    assert "Matrix, The (1999)" in result.text
    assert "Toy Story (1995)" not in result.text
    assert "screening.js" in result.text
def test_trailers_render_click_to_play_links_without_loading_iframe(db_client, monkeypatch):
    from app import trailers

    monkeypatch.setattr(trailers, "TRAILERS", {"2571": "aaaaaaa0001"})
    headers = {"Authorization": f"Bearer {_make_token()}"}
    for path in ("/recommendations/2571", "/screening?mood=future"):
        response = db_client.get(path, headers=headers)
        assert response.status_code == 200
        assert response.text.count('data-trailer-id="aaaaaaa0001"') == 1
        assert 'data-trailer-dialog' in response.text
        assert '<iframe' not in response.text
