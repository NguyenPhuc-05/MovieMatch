from __future__ import annotations

import os
import time
from datetime import datetime, timezone
from urllib.parse import urlsplit

import httpx


class ModelServiceError(RuntimeError):
    def __init__(self, message: str, status_code: int = 503):
        super().__init__(message)
        self.status_code = status_code


class MovieModelClient:
    def __init__(
        self,
        url: str | None = None,
        key: str | None = None,
        timeout: float | None = None,
        retries: int | None = None,
        transport=None,
    ):
        url = (url or os.getenv("MODEL_API_URL") or "http://127.0.0.1:8001").rstrip("/")
        key = key if key is not None else os.getenv("MODEL_API_KEY", "")
        headers = {"X-API-Key": key} if key else {}
        self.http = httpx.AsyncClient(
            base_url=url,
            headers=headers,
            timeout=timeout or float(os.getenv("MODEL_API_TIMEOUT_SECONDS", "25")),
            transport=transport,
        )
        self.url = url
        self.url_host = urlsplit(url).hostname
        self.retries = retries if retries is not None else int(os.getenv("MODEL_API_RETRIES", "2"))
        self.status = "waking"
        self.latency_ms: float | None = None
        self.last_ok_at: datetime | None = None
        self.last_error: str | None = None

    async def close(self) -> None:
        await self.http.aclose()

    async def _request(self, method: str, path: str, **kwargs) -> dict:
        last_error: Exception | None = None
        for attempt in range(self.retries + 1):
            started = time.monotonic()
            try:
                response = await self.http.request(method, path, **kwargs)
                response.raise_for_status()
                data = response.json()
                if not isinstance(data, dict):
                    raise ValueError("Model API response must be an object")
            except (httpx.HTTPError, ValueError) as exc:
                last_error = exc
                self.status = "down"
                self.last_error = type(exc).__name__
                retryable = not isinstance(exc, httpx.HTTPStatusError) or exc.response.status_code >= 500
                if attempt == self.retries or not retryable:
                    break
            else:
                self.status = "up"
                self.latency_ms = round((time.monotonic() - started) * 1000, 1)
                self.last_ok_at = datetime.now(timezone.utc)
                self.last_error = None
                return data
        status_code = (
            last_error.response.status_code
            if isinstance(last_error, httpx.HTTPStatusError)
            else 503
        )
        message = "Không tìm thấy tài nguyên mô hình" if status_code == 404 else "Model API tạm thời chưa sẵn sàng"
        raise ModelServiceError(message, status_code=status_code) from last_error

    async def health(self) -> dict:
        return await self._request("GET", "/health", timeout=60)

    async def metadata(self) -> dict:
        return await self._request("GET", "/api/v1/model")

    async def search(self, query: str, limit: int = 20) -> list[dict]:
        data = await self._request(
            "GET", "/api/v1/movies/search", params={"q": query, "limit": limit}
        )
        return list(data.get("items", []))

    async def popular(self, limit: int = 20, genre: str | None = None) -> list[dict]:
        params: dict[str, str | int] = {"limit": limit}
        if genre:
            params["genre"] = genre
        data = await self._request("GET", "/api/v1/movies/popular", params=params)
        return list(data.get("items", []))

    async def movie(self, movie_id: int) -> dict:
        return await self._request("GET", f"/api/v1/movies/{movie_id}")

    async def movies(self, movie_ids: list[int]) -> list[dict]:
        if not movie_ids:
            return []
        data = await self._request(
            "GET",
            "/api/v1/movies/batch",
            params={"ids": ",".join(str(movie_id) for movie_id in movie_ids[:50])},
        )
        return list(data.get("items", []))

    async def similar(self, movie_id: int, limit: int = 20) -> dict:
        return await self._request(
            "GET", f"/api/v1/movies/{movie_id}/similar", params={"limit": limit}
        )

    async def personalized(
        self, seeds: list[dict], limit: int = 20, *, exclude_ids: list[int] | None = None
    ) -> list[dict]:
        payload = {"seeds": seeds, "limit": limit}
        if exclude_ids:
            payload["exclude_ids"] = exclude_ids
        data = await self._request(
            "POST",
            "/api/v1/recommendations/personalized",
            json=payload,
        )
        return list(data.get("items", []))

    async def stats(self) -> dict:
        return await self._request("GET", "/api/v1/stats")

    def status_snapshot(self) -> dict:
        return {
            "status": self.status,
            "url_host": self.url_host,
            "latency_ms": self.latency_ms,
            "last_ok_at": self.last_ok_at,
            "last_error": self.last_error,
        }


_client: MovieModelClient | None = None


def get_model_client() -> MovieModelClient:
    global _client
    if _client is None:
        _client = MovieModelClient()
    return _client


async def close_model_client() -> None:
    global _client
    if _client is not None:
        await _client.close()
        _client = None
