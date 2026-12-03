"""Build the poster manifest from the MovieLens cross-reference and TMDB."""

import argparse
import csv
import json
import os
import time
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "app" / "poster_paths.json"


def fetch_poster(client, tmdb_id):
    for attempt in range(5):
        response = client.get(f"/3/movie/{tmdb_id}")
        if response.status_code == 404:
            return None
        if response.status_code == 429 or response.status_code >= 500:
            if attempt < 4:
                delay = response.headers.get("Retry-After", "")
                time.sleep(min(int(delay), 120) if delay.isdecimal() else 2**attempt)
                continue
        response.raise_for_status()
        return response.json().get("poster_path")


def save_manifest(posters):
    temporary = MANIFEST.with_suffix(".tmp")
    temporary.write_text(json.dumps(posters, separators=(",", ":"), sort_keys=True), encoding="utf-8")
    temporary.replace(MANIFEST)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--links", type=Path, default=ROOT / "data/ml-latest-small/links.csv")
    parser.add_argument("--limit", type=int, help="Only look up this many new titles")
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
            processed = 0
            for row in csv.DictReader(source):
                movie_id, tmdb_id = row["movieId"], row["tmdbId"]
                if movie_id in posters or not tmdb_id.isdecimal():
                    continue
                if args.limit is not None and processed >= args.limit:
                    break
                posters[movie_id] = fetch_poster(client, tmdb_id)
                processed += 1
                if processed % 50 == 0:
                    save_manifest(posters)
                    print(f"Processed {processed} titles in this run.", flush=True)
    finally:
        save_manifest(posters)
    print(f"Poster paths: {sum(bool(path) for path in posters.values())}/{len(posters)} looked up")


if __name__ == "__main__":
    main()
