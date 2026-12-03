"""Build the poster manifest from the MovieLens cross-reference and TMDB."""

import argparse
import csv
import json
import os
import time
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "app" / "poster_paths.json"


def fetch_poster(client, movie_key, by_imdb=False):
    for attempt in range(5):
        if by_imdb:
            response = client.get(
                f"/3/find/tt{movie_key}", params={"external_source": "imdb_id"}
            )
        else:
            response = client.get(f"/3/movie/{movie_key}")
        if response.status_code == 404:
            return None
        if response.status_code == 429 or response.status_code >= 500:
            if attempt < 4:
                delay = response.headers.get("Retry-After", "")
                time.sleep(min(int(delay), 120) if delay.isdecimal() else 2**attempt)
                continue
        response.raise_for_status()
        data = response.json()
        if by_imdb:
            matches = data.get("movie_results", [])
            return matches[0].get("poster_path") if len(matches) == 1 else None
        return data.get("poster_path")


def save_manifest(posters):
    temporary = MANIFEST.with_suffix(".tmp")
    temporary.write_text(json.dumps(posters, separators=(",", ":"), sort_keys=True), encoding="utf-8")
    temporary.replace(MANIFEST)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--links", type=Path, default=ROOT / "data/ml-latest-small/links.csv")
    parser.add_argument("--limit", type=int, help="Only look up this many new titles")
    parser.add_argument("--retry-imdb", action="store_true", help="Look up titles still missing a poster by IMDb ID")
    args = parser.parse_args()
    token = os.getenv("TMDB_READ_TOKEN", "").strip()
    if not token:
        parser.error("Set TMDB_READ_TOKEN to your TMDB API Read Access Token.")
    posters = json.loads(MANIFEST.read_text(encoding="utf-8")) if MANIFEST.exists() else {}
    try:
        with args.links.open(encoding="utf-8-sig", newline="") as source, httpx.Client(
            base_url="https://api.themoviedb.org",
            headers={"Authorization": f"Bearer {token}"},
            timeout=20,
        ) as client:
            rows = csv.DictReader(source)
            if args.retry_imdb:
                pending = [
                    (row["movieId"], row["imdbId"])
                    for row in rows
                    if not posters.get(row["movieId"]) and row["imdbId"].isdecimal()
                ][:args.limit]
            else:
                pending = [
                    (row["movieId"], row["tmdbId"])
                    for row in rows
                    if row["movieId"] not in posters and row["tmdbId"].isdecimal()
                ][:args.limit]
            lookup = partial(fetch_poster, client, by_imdb=args.retry_imdb)
            with ThreadPoolExecutor(max_workers=16) as workers:
                for start in range(0, len(pending), 28):
                    batch = pending[start:start + 28]
                    started = time.monotonic()
                    paths = workers.map(lookup, (tmdb_id for _, tmdb_id in batch))
                    for (movie_id, _), path in zip(batch, paths):
                        posters[movie_id] = path
                    if start % 280 == 0:
                        save_manifest(posters)
                        print(f"Processed {start + len(batch)}/{len(pending)} titles.", flush=True)
                    time.sleep(max(0, 1 - (time.monotonic() - started)))
    finally:
        save_manifest(posters)
    print(f"Poster paths: {sum(bool(path) for path in posters.values())}/{len(posters)} looked up")


if __name__ == "__main__":
    main()
