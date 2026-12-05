from app import trailers
from scripts.sync_trailers import choose_trailer


def test_chooses_official_youtube_trailer_over_newer_upload():
    unofficial = {"site": "YouTube", "type": "Trailer", "key": "aaaaaaa0001", "published_at": "2025"}
    official = {**unofficial, "official": True, "key": "aaaaaaa0002", "published_at": "2020"}
    teaser = {**official, "type": "Teaser", "key": "aaaaaaa0003", "published_at": "2026"}
    assert choose_trailer([unofficial, teaser, official]) == "aaaaaaa0002"
    assert choose_trailer([teaser, {**official, "key": "bad/id"}]) is None


def test_trailer_lookup_only_accepts_safe_youtube_ids(monkeypatch):
    monkeypatch.setattr(trailers, "TRAILERS", {"1": "aaaaaaa0001", "2": "bad/id"})
    assert trailers.trailer_id(1) == "aaaaaaa0001"
    assert trailers.trailer_id(2) is None
    assert trailers.trailer_id(3) is None
