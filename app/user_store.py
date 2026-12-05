from __future__ import annotations

from collections.abc import Iterable

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.models import UserActivity, UserProfile, UserRating, WatchlistItem


def ensure_profile(db: Session, user: dict) -> UserProfile:
    user_id = str(user["id"])
    profile = db.get(UserProfile, user_id)
    if profile is None:
        profile = UserProfile(user_id=user_id, email=user.get("email"))
        db.add(profile)
        db.commit()
        db.refresh(profile)
    elif user.get("email") and profile.email != user["email"]:
        profile.email = user["email"]
        db.commit()
        db.refresh(profile)
    return profile


def update_profile(
    db: Session,
    user: dict,
    display_name: str,
    favorite_genres: Iterable[str],
) -> UserProfile:
    profile = ensure_profile(db, user)
    profile.display_name = display_name.strip()[:80] or None
    profile.favorite_genres = "|".join(
        dict.fromkeys(value.strip() for value in favorite_genres if value.strip())
    )
    db.add(UserActivity(user_id=profile.user_id, event_type="profile_updated"))
    db.commit()
    db.refresh(profile)
    return profile


def get_ratings(db: Session, user_id: str) -> list[UserRating]:
    return list(
        db.scalars(
            select(UserRating)
            .where(UserRating.user_id == str(user_id))
            .order_by(UserRating.updated_at.desc())
        )
    )


def save_rating(db: Session, user_id: str, movie_id: int, rating: int) -> UserRating:
    key = {"user_id": str(user_id), "movie_id": movie_id}
    row = db.get(UserRating, (key["user_id"], movie_id))
    if row is None:
        row = UserRating(**key, rating=rating)
        db.add(row)
    else:
        row.rating = rating
    db.add(
        UserActivity(
            user_id=key["user_id"], event_type="rating_saved", movie_id=movie_id
        )
    )
    db.commit()
    db.refresh(row)
    return row


def watchlist_ids(db: Session, user_id: str) -> list[int]:
    return list(
        db.scalars(
            select(WatchlistItem.movie_id)
            .where(WatchlistItem.user_id == str(user_id))
            .order_by(WatchlistItem.created_at.desc())
        )
    )


def toggle_watchlist(
    db: Session, user_id: str, movie_id: int, *, add_if_missing: bool = True
) -> bool | None:
    key = (str(user_id), movie_id)
    row = db.get(WatchlistItem, key)
    if row is None:
        if not add_if_missing:
            return None
        db.add(WatchlistItem(user_id=key[0], movie_id=movie_id))
        added = True
    else:
        db.delete(row)
        added = False
    db.add(
        UserActivity(
            user_id=key[0],
            event_type="watchlist_added" if added else "watchlist_removed",
            movie_id=movie_id,
        )
    )
    db.commit()
    return added


def user_summary(db: Session, user_id: str) -> dict:
    user_id = str(user_id)
    rating_count = db.scalar(
        select(func.count()).select_from(UserRating).where(UserRating.user_id == user_id)
    )
    watchlist_count = db.scalar(
        select(func.count())
        .select_from(WatchlistItem)
        .where(WatchlistItem.user_id == user_id)
    )
    average_rating = db.scalar(
        select(func.avg(UserRating.rating)).where(UserRating.user_id == user_id)
    )
    return {
        "rating_count": int(rating_count or 0),
        "watchlist_count": int(watchlist_count or 0),
        "average_rating": round(float(average_rating), 2) if average_rating else None,
    }


def admin_summary(db: Session) -> dict:
    return {
        "profiles": int(db.scalar(select(func.count()).select_from(UserProfile)) or 0),
        "ratings": int(db.scalar(select(func.count()).select_from(UserRating)) or 0),
        "watchlist_items": int(
            db.scalar(select(func.count()).select_from(WatchlistItem)) or 0
        ),
        "activities": int(db.scalar(select(func.count()).select_from(UserActivity)) or 0),
    }


def clear_user_data(db: Session, user_id: str) -> None:
    user_id = str(user_id)
    db.execute(delete(UserRating).where(UserRating.user_id == user_id))
    db.execute(delete(WatchlistItem).where(WatchlistItem.user_id == user_id))
    db.execute(delete(UserActivity).where(UserActivity.user_id == user_id))
    db.commit()
