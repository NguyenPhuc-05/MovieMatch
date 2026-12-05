import json
import re
from pathlib import Path

MANIFEST = Path(__file__).with_name("trailer_ids.json")
TRAILERS = json.loads(MANIFEST.read_text(encoding="utf-8")) if MANIFEST.exists() else {}
VIDEO_ID = re.compile(r"[A-Za-z0-9_-]{11}")


def trailer_id(movie_id):
    key = TRAILERS.get(str(movie_id))
    return key if isinstance(key, str) and VIDEO_ID.fullmatch(key) else None
