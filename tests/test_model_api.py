import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base
from app.models import Movie, MovieSimilarity
from model_service.database import get_db
from model_service.main import app


@pytest.fixture()
def model_client(monkeypatch):
    monkeypatch.setenv("MODEL_API_KEY", "test-model-key")
    engine = create_engine(
        "sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    Session = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    Base.metadata.create_all(bind=engine)
    with Session() as db:
        db.add_all(
            [
                Movie(movie_id=1, title="Toy Story (1995)", genres="Animation|Comedy", average_rating=3.9, rating_count=215),
                Movie(movie_id=2, title="Toy Story 2 (1999)", genres="Animation|Comedy", average_rating=4.0, rating_count=180),
                Movie(movie_id=3, title="Matrix, The (1999)", genres="Action|Sci-Fi", average_rating=4.2, rating_count=278),
                Movie(movie_id=4, title="Inception (2010)", genres="Action|Sci-Fi", average_rating=4.1, rating_count=143),
            ]
        )
        db.add_all(
            [
                MovieSimilarity(movie_id=1, similar_movie_id=2, similarity=.8, common_raters=110, rank=1),
                MovieSimilarity(movie_id=1, similar_movie_id=4, similarity=.3, common_raters=35, rank=2),
                MovieSimilarity(movie_id=3, similar_movie_id=4, similarity=.7, common_raters=85, rank=1),
                MovieSimilarity(movie_id=3, similar_movie_id=2, similarity=.2, common_raters=22, rank=2),
            ]
        )
        db.commit()

    def override_get_db():
        with Session() as db:
            yield db

    app.dependency_overrides[get_db] = override_get_db
    try:
        with TestClient(app) as client:
            yield client
    finally:
        app.dependency_overrides.clear()
        Base.metadata.drop_all(bind=engine)
        engine.dispose()


def auth_headers():
    return {"X-API-Key": "test-model-key"}


def test_model_metadata_and_health_are_public(model_client):
    assert model_client.get("/health").json()["model_loaded"] is True
    metadata = model_client.get("/api/v1/model").json()
    assert metadata["model_version"] == "adjusted-cosine-significance-v1"
    assert metadata["offline_metrics"]["precision_at_10"] == 0.0662
    assert metadata["offline_metrics"]["popularity_precision_at_10"] == 0.1129


def test_catalog_endpoints_require_internal_key(model_client):
    assert model_client.get("/api/v1/movies/popular").status_code == 401
    assert model_client.get("/api/v1/movies/popular", headers=auth_headers()).status_code == 200


def test_search_similar_and_personalized(model_client):
    search = model_client.get(
        "/api/v1/movies/search?q=The+Matrix", headers=auth_headers()
    )
    assert search.status_code == 200
    assert search.json()["items"][0]["title"] == "Matrix, The (1999)"

    similar = model_client.get("/api/v1/movies/3/similar", headers=auth_headers())
    assert similar.status_code == 200
    assert similar.json()["items"][0]["title"] == "Inception (2010)"

    personalized = model_client.post(
        "/api/v1/recommendations/personalized",
        headers=auth_headers(),
        json={"seeds": [{"movie_id": 1, "weight": 1.0}, {"movie_id": 3, "weight": 1.5}], "limit": 10},
    )
    assert personalized.status_code == 200
    assert personalized.json()["items"][0]["title"] == "Inception (2010)"


def test_personalized_excludes_before_limiting(model_client):
    response = model_client.post(
        "/api/v1/recommendations/personalized",
        headers=auth_headers(),
        json={"seeds": [{"movie_id": 1}], "exclude_ids": [2], "limit": 1},
    )
    assert response.status_code == 200
    assert [item["movie_id"] for item in response.json()["items"]] == [4]
    response = model_client.post(
        "/api/v1/recommendations/personalized",
        headers=auth_headers(),
        json={"seeds": [{"movie_id": 1}], "exclude_ids": [0]},
    )
    assert response.status_code == 422

def test_catalog_batch(model_client):
    batch = model_client.get(
        "/api/v1/movies/batch?ids=1,2", headers=auth_headers()
    )
    assert batch.status_code == 200
    assert [item["movie_id"] for item in batch.json()["items"]] == [1, 2]


def test_model_stats(model_client):
    response = model_client.get("/api/v1/stats", headers=auth_headers())
    assert response.status_code == 200
    assert response.json()["movies"] == 4
    assert response.json()["similarities"] == 4
