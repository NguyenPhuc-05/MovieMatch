from __future__ import annotations

import sys
from collections import defaultdict
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.build_recommendations import (
    MOVIES_OUTPUT,
    SIMILARITIES_OUTPUT,
    build_similarity_table,
    load_data,
    prepare_sparse_matrix,
)

TOP_K = 10
RELEVANT_RATING_THRESHOLD = 4.0
MIN_USER_RATINGS_FOR_EVAL = 10
TEST_RATIO = 0.2
RANDOM_SEED = 42


def split_train_test(
    ratings: pd.DataFrame,
    test_ratio: float = TEST_RATIO,
    seed: int = RANDOM_SEED,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    rng = np.random.default_rng(seed)
    train_indices: list[int] = []
    test_indices: list[int] = []

    for _, group in ratings.groupby("userId"):
        idx = group.index.to_numpy()
        if len(idx) < MIN_USER_RATINGS_FOR_EVAL:
            train_indices.extend(idx.tolist())
            continue
        perm = rng.permutation(idx)
        n_test = max(1, int(round(len(idx) * test_ratio)))
        test_indices.extend(perm[:n_test].tolist())
        train_indices.extend(perm[n_test:].tolist())

    train_df = ratings.loc[train_indices].reset_index(drop=True)
    test_df = ratings.loc[test_indices].reset_index(drop=True)
    return train_df, test_df


def evaluate_precision_at_k(
    train_df: pd.DataFrame,
    test_df: pd.DataFrame,
    similarity_table: pd.DataFrame,
    k: int = TOP_K,
) -> dict[str, float | int]:
    # Build lookup: movie_id -> list of (similar_movie_id, similarity)
    sim_lookup: dict[int, list[tuple[int, float]]] = defaultdict(list)
    for row in similarity_table.itertuples(index=False):
        sim_lookup[int(row.movie_id)].append(
            (int(row.similar_movie_id), float(row.similarity))
        )

    # Popularity baseline ranking from train_df
    pop_counts = (
        train_df.groupby("movieId")["rating"]
        .agg(["count", "mean"])
        .sort_values(by=["count", "mean"], ascending=[False, False])
    )
    popular_movie_ids = [int(mid) for mid in pop_counts.index.tolist()]

    # User histories in train
    user_seen: dict[int, set[int]] = defaultdict(set)
    user_liked_train: dict[int, list[tuple[int, float]]] = defaultdict(list)
    for row in train_df.itertuples(index=False):
        uid = int(row.userId)
        mid = int(row.movieId)
        rating = float(row.rating)
        user_seen[uid].add(mid)
        if rating >= RELEVANT_RATING_THRESHOLD:
            user_liked_train[uid].append((mid, rating))

    # Ground-truth relevant movies in test
    user_relevant_test: dict[int, set[int]] = defaultdict(set)
    for row in test_df.itertuples(index=False):
        if float(row.rating) >= RELEVANT_RATING_THRESHOLD:
            user_relevant_test[int(row.userId)].add(int(row.movieId))

    cf_precisions: list[float] = []
    pop_precisions: list[float] = []
    cf_hits = 0
    pop_hits = 0
    evaluated_users = 0

    for uid, relevant in user_relevant_test.items():
        if not relevant or not user_liked_train.get(uid):
            continue
        evaluated_users += 1
        seen = user_seen[uid]

        # Item-Item CF scoring: sum(similarity * (rating - 3.5)) over user's liked train movies
        scores: dict[int, float] = defaultdict(float)
        for liked_mid, rating in user_liked_train[uid]:
            weight = max(0.5, rating - 3.5)
            for sim_mid, sim_score in sim_lookup.get(liked_mid, ()):
                if sim_mid not in seen:
                    scores[sim_mid] += sim_score * weight

        cf_recs = [
            mid for mid, _ in sorted(scores.items(), key=lambda x: x[1], reverse=True)[:k]
        ]
        # Pad with popularity if fewer than k candidates
        if len(cf_recs) < k:
            cf_set = set(cf_recs)
            for mid in popular_movie_ids:
                if mid not in seen and mid not in cf_set:
                    cf_recs.append(mid)
                    cf_set.add(mid)
                    if len(cf_recs) == k:
                        break

        pop_recs: list[int] = []
        for mid in popular_movie_ids:
            if mid not in seen:
                pop_recs.append(mid)
                if len(pop_recs) == k:
                    break

        cf_rel = len(set(cf_recs) & relevant)
        pop_rel = len(set(pop_recs) & relevant)
        cf_precisions.append(cf_rel / k)
        pop_precisions.append(pop_rel / k)
        if cf_rel > 0:
            cf_hits += 1
        if pop_rel > 0:
            pop_hits += 1

    return {
        "evaluated_users": evaluated_users,
        "cf_precision_at_10": float(np.mean(cf_precisions)) if cf_precisions else 0.0,
        "pop_precision_at_10": float(np.mean(pop_precisions)) if pop_precisions else 0.0,
        "cf_hit_rate_at_10": cf_hits / evaluated_users if evaluated_users else 0.0,
        "pop_hit_rate_at_10": pop_hits / evaluated_users if evaluated_users else 0.0,
    }


def print_qualitative_top10() -> None:
    movies_df = pd.read_csv(MOVIES_OUTPUT)
    sims_df = pd.read_csv(SIMILARITIES_OUTPUT)

    top10_popular = movies_df.sort_values(
        by=["rating_count", "average_rating"], ascending=[False, False]
    ).head(10)
    title_map = dict(zip(movies_df["movie_id"], movies_df["title"]))

    print("\n=== KIEM TRA DINH TINH TOP 10 GOI Y CUA 10 PHIM PHO BIEN ===")
    for movie in top10_popular.itertuples(index=False):
        recs = (
            sims_df[sims_df["movie_id"] == movie.movie_id]
            .sort_values("rank")
            .head(10)
        )
        print(
            f"\n[{movie.movie_id}] {movie.title} "
            f"(rating_count={movie.rating_count}, avg={movie.average_rating:.2f})"
        )
        for rec in recs.itertuples(index=False):
            rec_title = title_map.get(rec.similar_movie_id, str(rec.similar_movie_id))
            print(
                f"  {rec.rank:2d}. {rec_title} "
                f"(sim={rec.similarity:.4f}, common={rec.common_raters})"
            )


def main() -> None:
    _, ratings = load_data()
    train_df, test_df = split_train_test(ratings)
    matrix, observed, model_movie_ids = prepare_sparse_matrix(train_df)
    similarity_table = build_similarity_table(matrix, observed, model_movie_ids)
    metrics = evaluate_precision_at_k(train_df, test_df, similarity_table, k=TOP_K)

    print("=== DANH GIA OFFLINE (TRAIN 80% / TEST 20% PER USER) ===")
    print(f"Train ratings: {len(train_df):,} | Test ratings: {len(test_df):,}")
    print(f"Evaluated users: {metrics['evaluated_users']}")
    print(
        f"Item-Item CF (Adjusted Cosine) Precision@10: "
        f"{metrics['cf_precision_at_10']:.4f} "
        f"(HitRate@10: {metrics['cf_hit_rate_at_10']:.4f})"
    )
    print(
        f"Popularity Baseline           Precision@10: "
        f"{metrics['pop_precision_at_10']:.4f} "
        f"(HitRate@10: {metrics['pop_hit_rate_at_10']:.4f})"
    )

    print_qualitative_top10()


if __name__ == "__main__":
    main()
