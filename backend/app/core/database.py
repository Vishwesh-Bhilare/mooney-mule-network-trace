"""PostgreSQL connection handling (local by default, DATABASE_URL-configurable).

The app falls back to in-memory storage when PostgreSQL is unreachable, so a
missing database never breaks the Milestone-1 demo flow. Point DATABASE_URL at
any standard Postgres (local Docker, or a hosted instance such as Supabase)
and no code changes are needed.
"""
from __future__ import annotations

import logging
import os
from pathlib import Path

from sqlalchemy import create_engine, text
from sqlalchemy.orm import DeclarativeBase, sessionmaker

logger = logging.getLogger(__name__)

# Load repo-root .env if python-dotenv is installed (optional dependency path).
try:
    from dotenv import load_dotenv

    load_dotenv(Path(__file__).resolve().parents[3] / ".env")
except Exception:  # pragma: no cover - dotenv is optional at runtime
    pass

DEFAULT_URL = "postgresql+psycopg://trace:trace@localhost:5432/trace"


def _normalise_url(url: str) -> str:
    """Accept postgres:// / postgresql:// (e.g. hosted providers) and use psycopg v3."""
    if url.startswith("postgres://"):
        url = "postgresql://" + url[len("postgres://"):]
    if url.startswith("postgresql://"):
        url = "postgresql+psycopg://" + url[len("postgresql://"):]
    return url


DATABASE_URL = _normalise_url(os.getenv("DATABASE_URL", DEFAULT_URL))

engine = create_engine(DATABASE_URL, pool_pre_ping=True, future=True)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def init_db() -> None:
    """Create all tables if they do not exist. Raises if Postgres is unreachable."""
    from backend.app.models import tables  # noqa: F401 - registers models on Base

    Base.metadata.create_all(bind=engine)


def _short(exc: Exception) -> str:
    return f"{type(exc).__name__}: {str(exc).splitlines()[0][:140] if str(exc) else ''}"


def db_status() -> bool:
    """True if Postgres answers SELECT 1. Never raises."""
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return True
    except Exception as exc:
        logger.warning("PostgreSQL unavailable (%s); using in-memory fallback", _short(exc))
        return False
