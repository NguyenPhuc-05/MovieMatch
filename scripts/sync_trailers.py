"""Import one YouTube trailer per MovieLens title from TMDB."""

import argparse
import csv
import json
import os
import re
import time
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "app" / "trailer_ids.json"
VIDEO_ID = re.compile(r"[A-Za-z0-9_-]{11}")


def choose_trailer(videos):
    valid = [
        item for item in videos
        if item.get("site") == "YouTube" and item.get("type") == "Trailer"
        and isinstance(item.get("key"), str) and VIDEO_ID.fullmatch(item["key"])
    ]
    best = max(valid, key=lambda item: (item.get("official") is True, item.get("published_at") or ""), default=None)
    return best["key"] if best else None


def fetch_trailer(client, movie_id):
    for attempt in range(5):
        try:
            response = client.get(f"/3/movie/{movie_id}/videos")
        except httpx.TransportError:
            if attempt == 4:
                raise
            time.sleep(2**attempt)
            continue
        if response.status_code == 404:
            return None
        if (response.status_code == 429 or response.status_code >= 500) and attempt < 4:
            delay = response.headers.get("Retry-After", "")
            time.sleep(min(int(delay), 120) if delay.isdecimal() else 2**attempt)
            continue
        response.raise_for_status()
        return choose_trailer(response.json().get("results", []))


def save(trailers):
    temp = MANIFEST.with_suffix(".tmp")
    temp.write_text(json.dumps(trailers, separators=(",", ":"), sort_keys=True), encoding="utf-8")
    temp.replace(MANIFEST)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--links", type=Path, default=ROOT / "data/ml-latest-small/links.csv")
    args = parser.parse_args()
    token = os.getenv("TMDB_READ_TOKEN", "").strip()
    if not token:
        parser.error("Set the TMDB_READ_TOKEN environment variable.")
    trailers = json.loads(MANIFEST.read_text(encoding="utf-8")) if MANIFEST.exists() else {}
    with args.links.open(encoding="utf-8-sig", newline="") as source:
        jobs = [(r["movieId"], r["tmdbId"]) for r in csv.DictReader(source) if r["movieId"] not in trailers]
    try:
        with httpx.Client(base_url="https://api.themoviedb.org", headers={"Authorization": f"Bearer {token}"}, timeout=20) as client, ThreadPoolExecutor(max_workers=16) as workers:
            lookup = partial(fetch_trailer, client)
            for start in range(0, len(jobs), 28):
                batch = jobs[start:start + 28]
                started = time.monotonic()
                valid = [(movie, tmdb) for movie, tmdb in batch if tmdb.isdecimal()]
                for (movie, _), key in zip(valid, workers.map(lookup, (tmdb for _, tmdb in valid))):
                    trailers[movie] = key
                trailers.update((movie, None) for movie, tmdb in batch if not tmdb.isdecimal())
                if start % 280 == 0:
                    save(trailers)
                    print(f"Processed {start + len(batch)}/{len(jobs)} titles.", flush=True)
                time.sleep(max(0, 1 - (time.monotonic() - started)))
    finally:
        save(trailers)
    print(f"Trailers found: {sum(bool(key) for key in trailers.values())}/{len(trailers)}")


if __name__ == "__main__":
    main()
