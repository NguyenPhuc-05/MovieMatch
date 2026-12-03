import os

from sqlalchemy import create_engine, make_url
from sqlalchemy.orm import DeclarativeBase, sessionmaker


def normalize_database_url(url: str) -> str:
    if url.startswith("postgres://"):
        return url.replace("postgres://", "postgresql+psycopg://", 1)
    if url.startswith("postgresql://"):
        return url.replace("postgresql://", "postgresql+psycopg://", 1)
    return url


cluster_url = os.getenv("MOVIEMATCH_POSTGRES_CLUSTER_URL")
DATABASE_URL = (
    make_url(normalize_database_url(cluster_url)).set(database="moviematch")
    if cluster_url
    else normalize_database_url(
        os.getenv(
            "DATABASE_URL",
            "postgresql+psycopg://postgres:postgres@localhost:5432/moviematch",
        )
    )
)

engine = create_engine(
    DATABASE_URL,
    pool_pre_ping=True,
    pool_size=2,
    max_overflow=1,
    pool_timeout=10,
    pool_recycle=300,
)

SessionLocal = sessionmaker(
    bind=engine,
    autoflush=False,
    autocommit=False,
    expire_on_commit=False,
)


class Base(DeclarativeBase):
    pass


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def ensure_runtime_schema() -> None:
    """Create only MovieMatch's user-owned runtime tables.

    The reproducible MovieLens tables remain managed by scripts/schema.sql and the
    offline loading pipeline. Runtime tables are safe to create idempotently when
    a newly deployed web service first starts.
    """
    from app.models import UserActivity, UserProfile, UserRating, WatchlistItem

    Base.metadata.create_all(
        bind=engine,
        tables=[
            UserProfile.__table__,
            UserRating.__table__,
            WatchlistItem.__table__,
            UserActivity.__table__,
        ],
    )
