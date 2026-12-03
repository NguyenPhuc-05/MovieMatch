import os
from secrets import compare_digest
from typing import Annotated

from fastapi import HTTPException, Request, Security
from fastapi.security import APIKeyHeader

api_key = APIKeyHeader(name="X-API-Key", auto_error=False)


def require_model_key(
    request: Request,
    supplied: Annotated[str | None, Security(api_key)],
) -> None:
    configured = os.getenv("MODEL_API_KEY", "").strip()
    production = os.getenv("APP_ENV", "development").lower() == "production"
    if not configured and not production:
        return
    if not configured:
        raise HTTPException(status_code=503, detail="MODEL_API_KEY chưa được cấu hình")
    if not supplied or not compare_digest(configured.encode(), supplied.encode()):
        raise HTTPException(status_code=401, detail="Khóa API mô hình không hợp lệ")
