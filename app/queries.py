from sqlalchemy import text
from sqlalchemy.orm import Session

SEARCH_MOVIES = text("""
    SELECT movie_id, title, genres, average_rating, rating_count
    FROM movies
    WHERE LOWER(title) LIKE LOWER(:pattern)
    ORDER BY rating_count DESC, average_rating DESC
    LIMIT :limit
""")


def search_movies(db: Session, query: str, limit: int = 20) -> list:
    """Search movies matching all whitespace-separated keywords in title."""
    tokens = [part for part in query.strip().split() if part][:8]
    if not tokens:
        return []

    conditions = []
    params: dict[str, str | int] = {"limit": limit}
    for idx, token in enumerate(tokens):
        key = f"kw_{idx}"
        conditions.append(f"LOWER(title) LIKE LOWER(:{key})")
        params[key] = f"%{token}%"

    sql = text(
        f"""
        SELECT movie_id, title, genres, average_rating, rating_count
        FROM movies
        WHERE {' AND '.join(conditions)}
        ORDER BY rating_count DESC, average_rating DESC
        LIMIT :limit
        """
    )
    return db.execute(sql, params).mappings().all()

GET_MOVIE = text("""
    SELECT movie_id, title, genres, average_rating, rating_count
    FROM movies
    WHERE movie_id = :movie_id
""")

GET_SIMILAR_MOVIES = text("""
    SELECT
        m.movie_id,
        m.title,
        m.genres,
        m.average_rating,
        m.rating_count,
        s.similarity,
        s.common_raters,
        s.rank
    FROM movie_similarities AS s
    JOIN movies AS m ON m.movie_id = s.similar_movie_id
    WHERE s.movie_id = :movie_id
    ORDER BY s.rank
    LIMIT :limit
""")
