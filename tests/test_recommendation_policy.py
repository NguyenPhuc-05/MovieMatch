from recommendation_policy import build_seeds, rank_personalized


def test_build_seeds_prioritizes_recent_ratings_and_caps_the_list():
    ratings = [(101, 2), (102, 3), (103, 5)]
    assert build_seeds(ratings, [101, 104]) == [(102, 0.5), (103, 1.5), (104, 0.75)]
    assert build_seeds([(movie_id, 5) for movie_id in range(1, 25)])[-1] == (20, 1.5)


def test_ranking_has_no_popularity_padding_and_keeps_evidence_tiebreak():
    candidates = {
        1: [{"movie_id": 3, "similarity": 0.5, "rating_count": 10},
            {"movie_id": 4, "similarity": 0.25, "rating_count": 4}],
        2: [{"movie_id": 4, "similarity": 0.25, "rating_count": 4}],
    }
    results = rank_personalized([(1, 1), (2, 1)], candidates.__getitem__, 10)
    assert [(item["movie_id"], item["rank"]) for item in results] == [(4, 1), (3, 2)]
