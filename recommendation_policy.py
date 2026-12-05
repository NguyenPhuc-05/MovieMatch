"""Personalization policy shared by the web, Model API and offline evaluation."""

from collections.abc import Callable, Iterable

MAX_SEEDS = 20
NEIGHBOR_LIMIT = 50


def build_seeds(
    ratings: Iterable[tuple[int, float]], watchlist: Iterable[int] = ()
) -> list[tuple[int, float]]:
    """Accept most recent ratings and watchlist items first."""
    history = list(ratings)
    rated_ids = {movie_id for movie_id, _ in history}
    seeds = [
        (movie_id, max(0.25, (rating - 2) / 2))
        for movie_id, rating in history if rating >= 3
    ]
    seeds.extend((movie_id, 0.75) for movie_id in watchlist if movie_id not in rated_ids)
    return seeds[:MAX_SEEDS]


def rank_personalized(
    seeds: list[tuple[int, float]],
    neighbors: Callable[[int], Iterable[dict]],
    limit: int,
    exclude_ids: Iterable[int] = (),
) -> list[dict]:
    excluded = set(exclude_ids) | {movie_id for movie_id, _ in seeds}
    scores: dict[int, dict] = {}
    for movie_id, weight in seeds:
        for row in neighbors(movie_id):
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
