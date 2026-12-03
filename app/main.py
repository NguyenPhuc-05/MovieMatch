import os
from pathlib import Path

from fastapi import Depends, FastAPI, Form, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.auth import (
    AUTH_COOKIE_NAME,
    get_current_user,
    get_optional_user,
    get_sso_config,
    login_with_identity,
    register_with_identity,
)
from app.database import get_db
from app.queries import GET_MOVIE, GET_SIMILAR_MOVIES, search_movies

_AUTH_ERROR_MESSAGES = {
    "login_required": "Vui long dang nhap bang Identity SSO.",
}

BASE_DIR = Path(__file__).resolve().parent

app = FastAPI(
    title="MovieMatch",
    description="He thong goi y phim MovieLens theo item-item collaborative filtering.",
    version="1.0.0",
)

app.mount("/static", StaticFiles(directory=BASE_DIR / "static"), name="static")
templates = Jinja2Templates(directory=BASE_DIR / "templates")


def _is_secure_cookie() -> bool:
    return os.getenv("APP_ENV", "development").lower() == "production"


@app.get("/", response_class=HTMLResponse, include_in_schema=False)
def home(
    request: Request,
    q: str = Query(default="", max_length=100),
    auth_error: str | None = Query(default=None),
    user: dict | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
):
    movies = []
    clean_query = q.strip()
    if user and clean_query:
        movies = search_movies(db, clean_query, limit=20)

    resolved_auth_error = _AUTH_ERROR_MESSAGES.get(auth_error) if auth_error else None

    return templates.TemplateResponse(
        request=request,
        name="index.html",
        context={
            "query": clean_query,
            "movies": movies,
            "user": user,
            "auth_error": resolved_auth_error,
            "auth_mode": "login",
            "sso": get_sso_config(),
        },
    )


@app.post("/auth/login", include_in_schema=False)
async def auth_login(
    request: Request,
    email: str = Form(...),
    password: str = Form(...),
):
    try:
        token_data = await login_with_identity(email, password)
    except HTTPException as exc:
        return templates.TemplateResponse(
            request=request,
            name="index.html",
            context={
                "query": "",
                "movies": [],
                "user": None,
                "auth_error": exc.detail,
                "auth_mode": "login",
                "sso": get_sso_config(),
            },
            status_code=exc.status_code,
        )

    response = RedirectResponse(url="/", status_code=303)
    response.set_cookie(
        key=AUTH_COOKIE_NAME,
        value=token_data["access_token"],
        max_age=int(token_data.get("expires_in", 3600)),
        httponly=True,
        samesite="lax",
        secure=_is_secure_cookie(),
    )
    return response


@app.post("/auth/register", include_in_schema=False)
async def auth_register(
    request: Request,
    email: str = Form(...),
    password: str = Form(...),
):
    try:
        await register_with_identity(email, password)
        token_data = await login_with_identity(email, password)
    except HTTPException as exc:
        return templates.TemplateResponse(
            request=request,
            name="index.html",
            context={
                "query": "",
                "movies": [],
                "user": None,
                "auth_error": exc.detail,
                "auth_mode": "register",
                "sso": get_sso_config(),
            },
            status_code=exc.status_code,
        )

    response = RedirectResponse(url="/", status_code=303)
    response.set_cookie(
        key=AUTH_COOKIE_NAME,
        value=token_data["access_token"],
        max_age=int(token_data.get("expires_in", 3600)),
        httponly=True,
        samesite="lax",
        secure=_is_secure_cookie(),
    )
    return response


@app.post("/auth/logout", include_in_schema=False)
def auth_logout():
    response = RedirectResponse(url="/", status_code=303)
    response.delete_cookie(key=AUTH_COOKIE_NAME)
    return response


@app.get(
    "/recommendations/{movie_id}",
    response_class=HTMLResponse,
    include_in_schema=False,
)
def recommendation_page(
    request: Request,
    movie_id: int,
    user: dict | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
):
    if user is None:
        return RedirectResponse(
            url="/?auth_error=login_required",
            status_code=303,
        )

    movie = db.execute(GET_MOVIE, {"movie_id": movie_id}).mappings().first()
    if movie is None:
        raise HTTPException(status_code=404, detail="Khong tim thay phim.")

    recommendations = db.execute(
        GET_SIMILAR_MOVIES,
        {"movie_id": movie_id, "limit": 20},
    ).mappings().all()

    return templates.TemplateResponse(
        request=request,
        name="recommendations.html",
        context={"movie": movie, "recommendations": recommendations, "user": user},
    )


@app.get("/api/config", tags=["Auth"])
def public_config():
    config = get_sso_config()
    return {
        "app_name": "MovieMatch",
        "idp_api_url": config["idp_api_url"],
        "client_id": config["client_id"],
    }


@app.get("/api/profile", tags=["Auth"])
def profile(user: dict = Depends(get_current_user)):
    return user


@app.get("/api/movies", tags=["Movies"])
def search_movies_api(
    q: str = Query(min_length=1, max_length=100),
    limit: int = Query(default=10, ge=1, le=50),
    _user: dict = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    rows = search_movies(db, q, limit=limit)
    return [dict(row) for row in rows]


@app.get("/api/movies/{movie_id}/similar", tags=["Recommendations"])
def similar_movies_api(
    movie_id: int,
    limit: int = Query(default=20, ge=1, le=20),
    _user: dict = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    movie = db.execute(GET_MOVIE, {"movie_id": movie_id}).mappings().first()
    if movie is None:
        raise HTTPException(status_code=404, detail="Khong tim thay phim.")

    rows = db.execute(
        GET_SIMILAR_MOVIES,
        {"movie_id": movie_id, "limit": limit},
    ).mappings().all()
    return {
        "movie": dict(movie),
        "recommendations": [dict(row) for row in rows],
    }


@app.get("/health", include_in_schema=False)
def health(db: Session = Depends(get_db)):
    db.execute(text("SELECT 1"))
    return {"status": "ok", "database": "connected"}
