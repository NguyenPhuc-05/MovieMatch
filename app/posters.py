import json
import re
from pathlib import Path

MANIFEST = Path(__file__).with_name("poster_paths.json")
FALLBACK = "/static/cover-placeholder.svg"
PATH_PATTERN = re.compile(r"/[A-Za-z0-9_-]+\.(?:jpg|png|webp)")
POSTERS = json.loads(MANIFEST.read_text(encoding="utf-8")) if MANIFEST.exists() else {}


def poster_url(movie_id, size="w342"):
    path = POSTERS.get(str(movie_id))
    if isinstance(path, str) and PATH_PATTERN.fullmatch(path):
        return f"https://image.tmdb.org/t/p/{size}{path}"
    return FALLBACK
