from __future__ import annotations

from sqlalchemy import text
from sqlalchemy.orm import Session

MOVIE_COLUMNS = "movie_id, title, genres, average_rating, rating_count"

GET_MOVIE = text(
    f"SELECT {MOVIE_COLUMNS} FROM movies WHERE movie_id = :movie_id"
)

GET_SIMILAR = text(
    """
    SELECT m.movie_id, m.title, m.genres, m.average_rating, m.rating_count,
           s.similarity, s.common_raters, s.rank
    FROM movie_similarities AS s
    JOIN movies AS m ON m.movie_id = s.similar_movie_id
    WHERE s.movie_id = :movie_id
    ORDER BY s.rank
    LIMIT :limit
    """
)


def search_movies(db: Session, query: str, limit: int = 20) -> list[dict]:
    tokens = [part for part in query.strip().split() if part][:8]
    if not tokens:
        return []
    conditions = []
    params: dict[str, str | int] = {"limit": limit}
    for index, token in enumerate(tokens):
        key = f"kw_{index}"
        conditions.append(f"LOWER(title) LIKE LOWER(:{key})")
        params[key] = f"%{token}%"
    statement = text(
        f"""
        SELECT {MOVIE_COLUMNS}
        FROM movies
        WHERE {' AND '.join(conditions)}
        ORDER BY rating_count DESC, average_rating DESC
        LIMIT :limit
        """
    )
    return [dict(row) for row in db.execute(statement, params).mappings().all()]


def popular_movies(
    db: Session, limit: int = 20, genre: str | None = None
) -> list[dict]:
    where = ""
    params: dict[str, str | int] = {"limit": limit}
    if genre:
        where = "WHERE LOWER(genres) LIKE LOWER(:genre)"
        params["genre"] = f"%{genre.strip()}%"
    statement = text(
        f"""
        SELECT {MOVIE_COLUMNS},
               (average_rating * rating_count + 3.5 * 25) / (rating_count + 25)
                 AS weighted_score
        FROM movies
        {where}
        ORDER BY weighted_score DESC, rating_count DESC
        LIMIT :limit
        """
    )
    return [dict(row) for row in db.execute(statement, params).mappings().all()]


def movies_by_ids(db: Session, movie_ids: list[int]) -> list[dict]:
    unique_ids = list(dict.fromkeys(movie_ids))[:50]
    if not unique_ids:
        return []
    params = {f"id_{index}": movie_id for index, movie_id in enumerate(unique_ids)}
    placeholders = ", ".join(f":id_{index}" for index in range(len(unique_ids)))
    statement = text(
        f"SELECT {MOVIE_COLUMNS} FROM movies WHERE movie_id IN ({placeholders})"
    )
    rows = [dict(row) for row in db.execute(statement, params).mappings().all()]
    order = {movie_id: index for index, movie_id in enumerate(unique_ids)}
    return sorted(rows, key=lambda row: order[int(row["movie_id"])])


def similar_movies(db: Session, movie_id: int, limit: int = 20) -> list[dict]:
    return [
        dict(row)
        for row in db.execute(
            GET_SIMILAR, {"movie_id": movie_id, "limit": limit}
        ).mappings().all()
    ]


def personalized_movies(
    db: Session, seeds: list[tuple[int, float]], limit: int, exclude_ids=()
) -> list[dict]:
    excluded = set(exclude_ids) | {movie_id for movie_id, _ in seeds}
    scores: dict[int, dict] = {}
    for movie_id, weight in seeds:
        for row in similar_movies(db, movie_id, limit=50):
            candidate_id = int(row["movie_id"])
            if candidate_id in excluded:
                continue
            item = scores.setdefault(
                candidate_id,
                {
                    **row,
                    "personalized_score": 0.0,
                    "evidence_count": 0,
                    "seed_movies": [],
                },
            )
            item["personalized_score"] += max(0.0, float(row["similarity"])) * weight
            item["evidence_count"] += 1
            item["seed_movies"].append(movie_id)
    ranked = sorted(
        scores.values(),
        key=lambda item: (
            item["personalized_score"],
            item["evidence_count"],
            item["rating_count"],
        ),
        reverse=True,
    )
    for rank, item in enumerate(ranked[:limit], 1):
        item["rank"] = rank
        item["personalized_score"] = round(item["personalized_score"], 6)
    return ranked[:limit]


def catalog_stats(db: Session) -> dict:
    row = db.execute(
        text(
            """
            SELECT
              (SELECT COUNT(*) FROM movies) AS movies,
              (SELECT COUNT(*) FROM movie_similarities) AS similarities,
              (SELECT ROUND(CAST(AVG(average_rating) AS NUMERIC), 3) FROM movies
               WHERE rating_count > 0) AS average_rating
            """
        )
    ).mappings().one()
    return dict(row)
