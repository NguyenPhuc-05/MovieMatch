import time
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, HTTPException, Query
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from model_service.auth import require_model_key
from model_service.database import get_db
from model_service.queries import (
    GET_MOVIE,
    catalog_stats,
    movies_by_ids,
    personalized_movies,
    popular_movies,
    search_movies,
    similar_movies,
)
from model_service.schemas import PersonalizedRequest

MODEL_NAME = "Item-Item Collaborative Filtering"
MODEL_VERSION = "adjusted-cosine-significance-v1"


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.started_at = time.monotonic()
    yield


app = FastAPI(
    title="MovieMatch Model API",
    description=(
        "API mô hình độc lập: tìm phim, xếp hạng phổ biến, gợi ý tương tự "
        "và gợi ý đa hạt giống cá nhân hóa."
    ),
    version="2.0.0",
    lifespan=lifespan,
)


@app.get("/health", tags=["System"])
def health(db: Session = Depends(get_db)):
    try:
        ready = db.execute(
            text(
                "SELECT EXISTS (SELECT 1 FROM movies) "
                "AND EXISTS (SELECT 1 FROM movie_similarities)"
            )
        ).scalar_one()
    except SQLAlchemyError:
        ready = False
    if not ready:
        raise HTTPException(status_code=503, detail="Catalog mô hình chưa sẵn sàng")
    return {
        "status": "ok",
        "model_loaded": True,
        "model_name": MODEL_NAME,
        "model_version": MODEL_VERSION,
        "database": "connected",
        "uptime_seconds": round(time.monotonic() - app.state.started_at, 2),
    }


@app.get("/api/v1/model", tags=["Model"])
def model_metadata():
    return {
        "model_name": MODEL_NAME,
        "model_version": MODEL_VERSION,
        "algorithm": "Adjusted cosine + significance weighting",
        "dataset": "MovieLens Latest Small",
        "offline_metrics": {
            "precision_at_10": 0.0662,
            "hit_rate_at_10": 0.4387,
            "popularity_precision_at_10": 0.1129,
            "popularity_hit_rate_at_10": 0.5414,
        },
        "limits": {
            "min_ratings_per_movie": 10,
            "min_common_raters": 3,
            "significance_threshold": 10,
            "final_k": 20,
        },
    }


@app.get(
    "/api/v1/movies/search",
    dependencies=[Depends(require_model_key)],
    tags=["Catalog"],
)
def movie_search(
    q: str = Query(min_length=1, max_length=100),
    limit: int = Query(default=20, ge=1, le=50),
    db: Session = Depends(get_db),
):
    return {"query": q.strip(), "items": search_movies(db, q, limit)}


@app.get(
    "/api/v1/movies/popular",
    dependencies=[Depends(require_model_key)],
    tags=["Catalog"],
)
def movie_popular(
    limit: int = Query(default=20, ge=1, le=50),
    genre: str | None = Query(default=None, max_length=40),
    db: Session = Depends(get_db),
):
    return {"genre": genre, "items": popular_movies(db, limit, genre)}


@app.get(
    "/api/v1/movies/batch",
    dependencies=[Depends(require_model_key)],
    tags=["Catalog"],
)
def movie_batch(
    ids: str = Query(min_length=1, max_length=400),
    db: Session = Depends(get_db),
):
    try:
        movie_ids = [int(value) for value in ids.split(",") if value.strip()]
    except ValueError as exc:
        raise HTTPException(status_code=422, detail="Danh sách ids không hợp lệ") from exc
    if len(movie_ids) > 50 or any(movie_id <= 0 for movie_id in movie_ids):
        raise HTTPException(status_code=422, detail="Tối đa 50 movie id dương")
    return {"items": movies_by_ids(db, movie_ids)}


@app.get(
    "/api/v1/movies/{movie_id}",
    dependencies=[Depends(require_model_key)],
    tags=["Catalog"],
)
def movie_detail(movie_id: int, db: Session = Depends(get_db)):
    row = db.execute(GET_MOVIE, {"movie_id": movie_id}).mappings().first()
    if row is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy phim")
    return dict(row)


@app.get(
    "/api/v1/movies/{movie_id}/similar",
    dependencies=[Depends(require_model_key)],
    tags=["Recommendations"],
)
def movie_similar(
    movie_id: int,
    limit: int = Query(default=20, ge=1, le=50),
    db: Session = Depends(get_db),
):
    movie = db.execute(GET_MOVIE, {"movie_id": movie_id}).mappings().first()
    if movie is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy phim")
    return {"movie": dict(movie), "items": similar_movies(db, movie_id, limit)}


@app.post(
    "/api/v1/recommendations/personalized",
    dependencies=[Depends(require_model_key)],
    tags=["Recommendations"],
)
def personalized(payload: PersonalizedRequest, db: Session = Depends(get_db)):
    seeds = [(item.movie_id, item.weight) for item in payload.seeds]
    return {
        "model_name": MODEL_NAME,
        "model_version": MODEL_VERSION,
        "seed_count": len(seeds),
        "items": personalized_movies(db, seeds, payload.limit, payload.exclude_ids),
    }


@app.get(
    "/api/v1/stats",
    dependencies=[Depends(require_model_key)],
    tags=["Model"],
)
def stats(db: Session = Depends(get_db)):
    return catalog_stats(db)
