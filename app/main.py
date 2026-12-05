from __future__ import annotations

import os
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, Form, HTTPException, Query, Request
from fastapi.exception_handlers import http_exception_handler
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from app.posters import POSTERS, poster_url
from sqlalchemy import text
from sqlalchemy.orm import Session
from recommendation_policy import build_seeds

from app.auth import (
    AUTH_COOKIE_NAME,
    SSOUnavailable,
    get_current_user,
    get_optional_user,
    get_public_user,
    get_sso_config,
    login_with_identity,
    register_with_identity,
)
from app.database import ensure_runtime_schema, get_db
from app.model_client import ModelServiceError, MovieModelClient, close_model_client, get_model_client
from app.models import UserRating
from app.trailers import trailer_id
from app.user_store import (
    admin_summary,
    clear_user_data,
    ensure_profile,
    get_ratings,
    save_rating,
    toggle_watchlist,
    update_profile,
    user_summary,
    watchlist_ids,
)

BASE_DIR = Path(__file__).resolve().parent
GENRES = [
    "Action", "Adventure", "Animation", "Children", "Comedy", "Crime",
    "Documentary", "Drama", "Fantasy", "Horror", "Mystery", "Romance",
    "Sci-Fi", "Thriller",
]
_AUTH_ERROR_MESSAGES = {
    "login_required": "Vui lòng đăng nhập bằng Identity SSO để tiếp tục.",
}


@asynccontextmanager
async def lifespan(app: FastAPI):
    if os.getenv("AUTO_CREATE_RUNTIME_SCHEMA", "false").lower() in {"1", "true", "yes"}:
        ensure_runtime_schema()
    yield
    await close_model_client()


app = FastAPI(
    title="MovieMatch Web",
    description="Trải nghiệm khám phá và cá nhân hóa phim dùng Identity SSO.",
    version="2.0.0",
    lifespan=lifespan,
)
app.mount("/static", StaticFiles(directory=BASE_DIR / "static"), name="static")
templates = Jinja2Templates(directory=BASE_DIR / "templates")
templates.env.globals["poster_url"] = poster_url
templates.env.globals["trailer_id"] = trailer_id
templates.env.globals["poster_source_enabled"] = any(POSTERS.values())


def _is_secure_cookie() -> bool:
    return os.getenv("APP_ENV", "development").lower() == "production"


def _safe_next(value: str | None) -> str:
    return value if value and value.startswith("/") and not value.startswith("//") else "/"


def _base_context(
    request: Request,
    user: dict | None,
    model: MovieModelClient,
    active_tab: str,
    **extra,
) -> dict:
    return {
        "request": request,
        "user": user,
        "active_tab": active_tab,
        "model_status": model.status_snapshot(),
        "model_api_url": model.url,
        **extra,
    }


def _require_owner(user: dict) -> None:
    if not user.get("is_owner"):
        raise HTTPException(status_code=403, detail="Yêu cầu quyền quản trị viên")


@app.exception_handler(SSOUnavailable)
async def sso_unavailable_page(request: Request, exc: SSOUnavailable):
    if request.url.path.startswith("/api/"):
        return await http_exception_handler(request, exc)
    model = get_model_client()
    return templates.TemplateResponse(
        request=request,
        name="sso_unavailable.html",
        context=_base_context(request, None, model, ""),
        status_code=503,
    )


@app.get("/", response_class=HTMLResponse, include_in_schema=False)
async def home(
    request: Request,
    auth_error: str | None = Query(default=None),
    user: dict | None = Depends(get_public_user),
    db: Session = Depends(get_db),
    model: MovieModelClient = Depends(get_model_client),
):
    popular: list[dict] = []
    model_error = None
    profile = None
    if user:
        profile = ensure_profile(db, user)
        try:
            popular = await model.popular(limit=12)
        except ModelServiceError as exc:
            model_error = str(exc)
    return templates.TemplateResponse(
        request=request,
        name="index.html",
        context=_base_context(
            request, user, model, "home", sso=get_sso_config(),
            auth_error=_AUTH_ERROR_MESSAGES.get(auth_error), profile=profile,
            popular=popular, model_error=model_error,
        ),
    )


@app.post("/auth/login", include_in_schema=False)
async def auth_login(
    request: Request,
    email: str = Form(...),
    password: str = Form(...),
    model: MovieModelClient = Depends(get_model_client),
):
    try:
        token_data = await login_with_identity(email, password)
    except HTTPException as exc:
        return templates.TemplateResponse(
            request=request,
            name="index.html",
            context=_base_context(
                request, None, model, "home", sso=get_sso_config(),
                auth_error=exc.detail, profile=None, popular=[], model_error=None,
            ),
            status_code=exc.status_code,
        )
    response = RedirectResponse(url="/", status_code=303)
    response.set_cookie(
        key=AUTH_COOKIE_NAME, value=token_data["access_token"],
        max_age=int(token_data.get("expires_in", 3600)), httponly=True,
        samesite="lax", secure=_is_secure_cookie(),
    )
    return response


@app.post("/auth/register", include_in_schema=False)
async def auth_register(
    request: Request,
    email: str = Form(...),
    password: str = Form(...),
    model: MovieModelClient = Depends(get_model_client),
):
    try:
        await register_with_identity(email, password)
        token_data = await login_with_identity(email, password)
    except HTTPException as exc:
        return templates.TemplateResponse(
            request=request,
            name="index.html",
            context=_base_context(
                request, None, model, "home", sso=get_sso_config(),
                auth_error=exc.detail, profile=None, popular=[], model_error=None,
            ),
            status_code=exc.status_code,
        )
    response = RedirectResponse(url="/", status_code=303)
    response.set_cookie(
        key=AUTH_COOKIE_NAME, value=token_data["access_token"],
        max_age=int(token_data.get("expires_in", 3600)), httponly=True,
        samesite="lax", secure=_is_secure_cookie(),
    )
    return response


@app.post("/auth/logout", include_in_schema=False)
def auth_logout():
    response = RedirectResponse(url="/", status_code=303)
    response.delete_cookie(key=AUTH_COOKIE_NAME)
    return response


@app.get("/discover", response_class=HTMLResponse, include_in_schema=False)
async def discover(
    request: Request,
    q: str = Query(default="", max_length=100),
    genre: str = Query(default="", max_length=40),
    user: dict | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
    model: MovieModelClient = Depends(get_model_client),
):
    if user is None:
        return RedirectResponse(url="/?auth_error=login_required", status_code=303)
    ensure_profile(db, user)
    items: list[dict] = []
    error = None
    try:
        items = await model.search(q, 30) if q.strip() else await model.popular(30, genre or None)
    except ModelServiceError as exc:
        error = str(exc)
    return templates.TemplateResponse(
        request=request,
        name="discover.html",
        context=_base_context(
            request, user, model, "discover", query=q.strip(), genre=genre,
            genres=GENRES, movies=items,
            watchlist=set(watchlist_ids(db, user["id"])), error=error,
        ),
    )


@app.get("/recommendations/{movie_id}", response_class=HTMLResponse, include_in_schema=False)
async def recommendation_page(
    request: Request,
    movie_id: int,
    user: dict | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
    model: MovieModelClient = Depends(get_model_client),
):
    if user is None:
        return RedirectResponse(url="/?auth_error=login_required", status_code=303)
    try:
        payload = await model.similar(movie_id, 20)
    except ModelServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
    rating = db.get(UserRating, (str(user["id"]), movie_id))
    return templates.TemplateResponse(
        request=request,
        name="recommendations.html",
        context=_base_context(
            request, user, model, "discover", movie=payload["movie"],
            recommendations=payload.get("items", []),
            watchlist=set(watchlist_ids(db, user["id"])),
            selected_rating=rating.rating if rating else None,
        ),
    )


@app.get("/for-you", response_class=HTMLResponse, include_in_schema=False)
async def for_you(
    request: Request,
    user: dict | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
    model: MovieModelClient = Depends(get_model_client),
):
    if user is None:
        return RedirectResponse(url="/?auth_error=login_required", status_code=303)
    ratings = get_ratings(db, user["id"])
    watch_ids = watchlist_ids(db, user["id"])
    rated_ids = {row.movie_id for row in ratings}
    seeds = [
        {"movie_id": movie_id, "weight": weight}
        for movie_id, weight in build_seeds(
            ((row.movie_id, row.rating) for row in ratings), watch_ids
        )
    ]
    items: list[dict] = []
    error = None
    if seeds:
        try:
            items = await model.personalized(seeds, 30, exclude_ids=sorted(rated_ids | set(watch_ids)))
        except ModelServiceError as exc:
            error = str(exc)
    return templates.TemplateResponse(
        request=request,
        name="for_you.html",
        context=_base_context(
            request, user, model, "for_you", movies=items, seed_count=len(seeds),
            rating_count=len(ratings), watchlist_count=len(watch_ids),
            watchlist=set(watch_ids), error=error,
        ),
    )


SCREENING_MOODS = {
    "all": ("Cho mình bất ngờ", None),
    "fun": ("Muốn cười", "Comedy"),
    "adventure": ("Muốn phiêu lưu", "Adventure"),
    "mystery": ("Muốn phá án", "Mystery"),
    "future": ("Muốn tới tương lai", "Sci-Fi"),
    "romance": ("Muốn chút lãng mạn", "Romance"),
}


@app.get("/screening", response_class=HTMLResponse, include_in_schema=False)
async def screening_room(
    request: Request,
    mood: str = Query(default="all", max_length=20),
    user: dict | None = Depends(get_optional_user),
    model: MovieModelClient = Depends(get_model_client),
):
    if user is None:
        return RedirectResponse(url="/?auth_error=login_required", status_code=303)
    mood = mood if mood in SCREENING_MOODS else "all"
    label, genre = SCREENING_MOODS[mood]
    movies = []
    error = None
    try:
        movies = await model.popular(limit=24, genre=genre)
    except ModelServiceError as exc:
        error = str(exc)
    return templates.TemplateResponse(
        request=request,
        name="screening.html",
        context=_base_context(
            request, user, model, "screening", mood=mood, mood_label=label,
            moods=SCREENING_MOODS, movies=movies, error=error,
        ),
    )


@app.get("/profile", response_class=HTMLResponse, include_in_schema=False)
async def profile_page(
    request: Request,
    user: dict | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
    model: MovieModelClient = Depends(get_model_client),
):
    if user is None:
        return RedirectResponse(url="/?auth_error=login_required", status_code=303)
    profile = ensure_profile(db, user)
    ratings = get_ratings(db, user["id"])
    watch_ids = watchlist_ids(db, user["id"])
    movie_ids = list(dict.fromkeys([row.movie_id for row in ratings] + watch_ids))[:50]
    movie_map: dict[int, dict] = {}
    try:
        movie_map = {movie["movie_id"]: movie for movie in await model.movies(movie_ids)}
    except ModelServiceError:
        pass
    return templates.TemplateResponse(
        request=request,
        name="profile.html",
        context=_base_context(
            request, user, model, "profile", profile=profile,
            favorite_genres=set(profile.favorite_genres.split("|")) if profile.favorite_genres else set(),
            genres=GENRES, summary=user_summary(db, user["id"]), ratings=ratings,
            watchlist=watch_ids, movie_map=movie_map,
        ),
    )


@app.post("/profile", include_in_schema=False)
def profile_update(
    display_name: str = Form(default="", max_length=80),
    favorite_genres: list[str] = Form(default=[]),
    user: dict = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    update_profile(db, user, display_name, favorite_genres)
    return RedirectResponse(url="/profile?saved=1", status_code=303)


async def _require_catalog_movie(movie_id: int, model: MovieModelClient) -> None:
    try:
        await model.movie(movie_id)
    except ModelServiceError as exc:
        if exc.status_code == 404:
            raise HTTPException(status_code=404, detail="Không tìm thấy phim") from exc
        raise HTTPException(status_code=503, detail="Model API tạm thời chưa sẵn sàng") from exc


@app.post("/ratings/{movie_id}", include_in_schema=False)
async def rate_movie(
    movie_id: int,
    rating: int = Form(..., ge=1, le=5),
    next_url: str = Form(default="/for-you"),
    user: dict = Depends(get_current_user),
    db: Session = Depends(get_db),
    model: MovieModelClient = Depends(get_model_client),
):
    await _require_catalog_movie(movie_id, model)
    save_rating(db, user["id"], movie_id, rating)
    return RedirectResponse(url=_safe_next(next_url), status_code=303)


@app.post("/watchlist/{movie_id}", include_in_schema=False)
async def watchlist_toggle(
    movie_id: int,
    next_url: str = Form(default="/discover"),
    user: dict = Depends(get_current_user),
    db: Session = Depends(get_db),
    model: MovieModelClient = Depends(get_model_client),
):
    removed = toggle_watchlist(db, user["id"], movie_id, add_if_missing=False)
    if removed is None:
        await _require_catalog_movie(movie_id, model)
        toggle_watchlist(db, user["id"], movie_id)
    return RedirectResponse(url=_safe_next(next_url), status_code=303)


@app.post("/profile/clear", include_in_schema=False)
def profile_clear(user: dict = Depends(get_current_user), db: Session = Depends(get_db)):
    clear_user_data(db, user["id"])
    return RedirectResponse(url="/profile?cleared=1", status_code=303)


@app.get("/about", response_class=HTMLResponse, include_in_schema=False)
async def about(
    request: Request,
    user: dict | None = Depends(get_public_user),
    model: MovieModelClient = Depends(get_model_client),
):
    metadata = None
    try:
        metadata = await model.metadata()
    except ModelServiceError:
        pass
    return templates.TemplateResponse(
        request=request,
        name="about.html",
        context=_base_context(
            request, user, model, "about", metadata=metadata, sso=get_sso_config()
        ),
    )


@app.get("/admin", response_class=HTMLResponse, include_in_schema=False)
async def admin(
    request: Request,
    user: dict = Depends(get_current_user),
    db: Session = Depends(get_db),
    model: MovieModelClient = Depends(get_model_client),
):
    _require_owner(user)
    catalog = None
    health_data = None
    error = None
    try:
        catalog = await model.stats()
        health_data = await model.health()
    except ModelServiceError as exc:
        error = str(exc)
    return templates.TemplateResponse(
        request=request,
        name="admin.html",
        context=_base_context(
            request, user, model, "admin", users=admin_summary(db), catalog=catalog,
            health=health_data, error=error, web_version=app.version,
        ),
    )


@app.get("/api/config", tags=["Auth"])
def public_config(model: MovieModelClient = Depends(get_model_client)):
    config = get_sso_config()
    return {
        "app_name": "MovieMatch", "surface": "web", "idp_api_url": config["idp_api_url"],
        "client_id": config["client_id"], "model_api_url": model.url,
    }


@app.get("/api/profile", tags=["Auth"])
def profile_api(user: dict = Depends(get_current_user), db: Session = Depends(get_db)):
    profile = ensure_profile(db, user)
    return {
        **user, "display_name": profile.display_name,
        "favorite_genres": profile.favorite_genres.split("|") if profile.favorite_genres else [],
        **user_summary(db, user["id"]),
    }


@app.get("/api/movies", tags=["Catalog"])
async def search_movies_api(
    q: str = Query(min_length=1, max_length=100),
    limit: int = Query(default=10, ge=1, le=50),
    _user: dict = Depends(get_current_user),
    model: MovieModelClient = Depends(get_model_client),
):
    try:
        return await model.search(q, limit)
    except ModelServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


@app.get("/api/movies/{movie_id}/similar", tags=["Recommendations"])
async def similar_movies_api(
    movie_id: int,
    limit: int = Query(default=20, ge=1, le=50),
    _user: dict = Depends(get_current_user),
    model: MovieModelClient = Depends(get_model_client),
):
    try:
        payload = await model.similar(movie_id, limit)
    except ModelServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
    return {
        "movie": payload.get("movie"),
        "recommendations": payload.get("items", []),
        "model_api_url": model.url,
    }


@app.get("/health", include_in_schema=False)
def health(db: Session = Depends(get_db), model: MovieModelClient = Depends(get_model_client)):
    db.execute(text("SELECT 1"))
    return {
        "status": "ok", "database": "connected",
        "model_api": model.status_snapshot(), "version": app.version,
    }


@app.get("/ready", include_in_schema=False)
async def ready(model: MovieModelClient = Depends(get_model_client)):
    try:
        catalog_ready = bool(await model.popular(limit=1))
    except ModelServiceError:
        catalog_ready = False
    if not catalog_ready:
        raise HTTPException(status_code=503, detail="Chưa kết nối được catalog mô hình")
    return {"status": "ready", "model_api": "connected"}
