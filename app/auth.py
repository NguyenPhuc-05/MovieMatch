from __future__ import annotations

import hashlib
import os
import time

import httpx
import jwt
from fastapi import Depends, HTTPException, Request, Security, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

security = HTTPBearer(auto_error=False)

AUTH_COOKIE_NAME = "moviematch_token"
IDENTITY_TIMEOUT_SECONDS = float(os.getenv("IDENTITY_TIMEOUT_SECONDS", "75"))

# Digests of known example secrets from previous projects.
_PUBLIC_SECRET_DIGESTS = {
    "57dc58ab6a5430ed24e4790c53e8e116fcee101d28b7ae6e693a6b4e4f7d1e9f",
    "9fea218fda99ce46fc1c1eeab3665cdeaa6c5682c068b6455e3116bdd05d6d86",
}

_REMOTE_USER_CACHE: dict[str, tuple[float, dict]] = {}


def get_sso_config() -> dict:
    return {
        "idp_api_url": os.getenv(
            "IDP_API_URL", "https://identity-service-v2.onrender.com"
        ).rstrip("/"),
        "client_id": os.getenv("CLIENT_ID", "project-four-api"),
        "verify_tokens_with_identity": os.getenv(
            "VERIFY_TOKENS_WITH_IDENTITY", "true"
        ).lower()
        in ("1", "true", "yes"),
        "cache_seconds": max(
            0, min(300, int(os.getenv("IDENTITY_VERIFICATION_CACHE_SECONDS", "30")))
        ),
        "jwt_secret": os.getenv("JWT_SECRET", ""),
    }


def _validate_secret(raw_secret: str) -> str:
    secret = raw_secret.strip()
    if len(secret) < 32:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Identity SSO is not configured.",
        )
    if hashlib.sha256(secret.encode("utf-8")).hexdigest() in _PUBLIC_SECRET_DIGESTS:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="JWT_SECRET is a publicly known example value.",
        )
    return secret


def _audience_matches(payload: dict, client_id: str) -> bool:
    audience = payload.get("aud")
    if isinstance(audience, str):
        return audience == client_id
    if isinstance(audience, list):
        return client_id in audience
    return False


def _unauthorized(detail: str) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail=detail,
        headers={"WWW-Authenticate": "Bearer"},
    )


def _parse_identity_json(response: httpx.Response) -> dict:
    if not response.content:
        return {}
    try:
        data = response.json()
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Identity SSO returned an invalid response.",
        ) from exc
    if not isinstance(data, dict):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Identity SSO returned an invalid response.",
        )
    return data


async def _verify_with_identity(token: str, config: dict) -> dict:
    cache_key = hashlib.sha256(token.encode("utf-8")).hexdigest()
    cached = _REMOTE_USER_CACHE.get(cache_key)
    now = time.monotonic()
    if cached and cached[0] > now:
        return cached[1]

    try:
        async with httpx.AsyncClient(
            timeout=IDENTITY_TIMEOUT_SECONDS, follow_redirects=True
        ) as client:
            response = await client.get(
                f"{config['idp_api_url']}/me",
                headers={"Authorization": f"Bearer {token}"},
            )
    except httpx.HTTPError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Identity SSO is temporarily unavailable.",
        ) from exc

    if response.status_code in (401, 403):
        raise _unauthorized("Token khong hop le hoac da het han.")
    if response.status_code >= 500:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Identity SSO is temporarily unavailable.",
        )
    if not response.is_success:
        raise _unauthorized("Identity SSO tu choi token.")

    user = _parse_identity_json(response)
    if "id" not in user:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Identity SSO returned an invalid response.",
        )
    normalized = {
        "id": str(user["id"]),
        "email": user.get("email"),
        "is_owner": bool(user.get("is_owner", False)),
    }

    ttl = config["cache_seconds"]
    if ttl:
        if len(_REMOTE_USER_CACHE) >= 1024:
            expired = [k for k, (exp, _) in _REMOTE_USER_CACHE.items() if exp <= now]
            for k in expired:
                _REMOTE_USER_CACHE.pop(k, None)
            if len(_REMOTE_USER_CACHE) >= 1024:
                _REMOTE_USER_CACHE.pop(next(iter(_REMOTE_USER_CACHE)))
        _REMOTE_USER_CACHE[cache_key] = (now + ttl, normalized)
    return normalized


async def verify_token(token: str) -> dict:
    config = get_sso_config()
    if config["verify_tokens_with_identity"]:
        try:
            unverified = jwt.decode(
                token,
                options={
                    "verify_signature": False,
                    "verify_exp": False,
                    "verify_aud": False,
                },
            )
        except jwt.PyJWTError as exc:
            raise _unauthorized("Token khong hop le.") from exc
        if not _audience_matches(unverified, config["client_id"]):
            raise _unauthorized(f"Token khong danh cho {config['client_id']}.")
        user = await _verify_with_identity(token, config)
        return {**user, "aud": unverified.get("aud")}

    try:
        payload = jwt.decode(
            token,
            _validate_secret(config["jwt_secret"]),
            algorithms=["HS256"],
            audience=config["client_id"],
        )
    except jwt.ExpiredSignatureError as exc:
        raise _unauthorized("Phien dang nhap da het han.") from exc
    except jwt.InvalidAudienceError as exc:
        raise _unauthorized(f"Token khong danh cho {config['client_id']}.") from exc
    except jwt.PyJWTError as exc:
        raise _unauthorized("Token khong hop le.") from exc

    subject = payload.get("sub")
    if not subject:
        raise _unauthorized("Token thieu subject.")
    return {
        "id": str(subject),
        "email": payload.get("email"),
        "is_owner": bool(payload.get("is_owner", False)),
        "aud": payload.get("aud"),
    }


def _extract_token(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None,
) -> str | None:
    if credentials is not None and credentials.credentials:
        return credentials.credentials
    return request.cookies.get(AUTH_COOKIE_NAME)


async def get_current_user(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Security(security),
) -> dict:
    token = _extract_token(request, credentials)
    if not token:
        raise _unauthorized("Yeu cau dang nhap.")
    return await _verify_session(token)


class SSOUnavailable(HTTPException):
    pass


async def _verify_session(token: str) -> dict:
    try:
        return await verify_token(token)
    except HTTPException as exc:
        if exc.status_code == 503:
            raise SSOUnavailable(status_code=503, detail=exc.detail, headers=exc.headers) from exc
        raise


async def get_optional_user(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Security(security),
) -> dict | None:
    token = _extract_token(request, credentials)
    if not token:
        return None
    try:
        return await _verify_session(token)
    except HTTPException as exc:
        if exc.status_code == 401:
            return None
        raise


async def get_public_user(request: Request, credentials=Security(security)) -> dict | None:
    try:
        return await get_optional_user(request, credentials)
    except SSOUnavailable:
        request.state.sso_unavailable = True
        return None


async def login_with_identity(email: str, password: str) -> dict:
    config = get_sso_config()
    try:
        async with httpx.AsyncClient(
            timeout=IDENTITY_TIMEOUT_SECONDS, follow_redirects=True
        ) as client:
            response = await client.post(
                f"{config['idp_api_url']}/login",
                json={
                    "email": email.strip(),
                    "password": password,
                    "client_id": config["client_id"],
                },
            )
    except httpx.HTTPError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Khong the ket noi toi Identity SSO.",
        ) from exc

    data = _parse_identity_json(response)
    if response.status_code >= 500:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Identity SSO is temporarily unavailable.",
        )
    if not response.is_success:
        raise HTTPException(
            status_code=response.status_code,
            detail=data.get("detail", "Dang nhap that bai."),
        )
    if "access_token" not in data:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Identity SSO returned an invalid response.",
        )
    return data


async def register_with_identity(email: str, password: str) -> dict:
    config = get_sso_config()
    try:
        async with httpx.AsyncClient(
            timeout=IDENTITY_TIMEOUT_SECONDS, follow_redirects=True
        ) as client:
            response = await client.post(
                f"{config['idp_api_url']}/register",
                json={"email": email.strip(), "password": password},
            )
    except httpx.HTTPError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Khong the ket noi toi Identity SSO.",
        ) from exc

    data = _parse_identity_json(response)
    if response.status_code >= 500:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Identity SSO is temporarily unavailable.",
        )
    if not response.is_success:
        detail = data.get("detail", "Dang ky that bai.")
        if isinstance(detail, list):
            detail = "; ".join(str(item.get("msg", item)) for item in detail)
        raise HTTPException(status_code=response.status_code, detail=detail)
    return data
