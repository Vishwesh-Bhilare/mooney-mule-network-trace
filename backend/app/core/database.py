"""PostgreSQL connection handling (Supabase via DATABASE_URL — the only database).

The app falls back to in-memory storage when Supabase is unreachable, so a
missing database never breaks the Milestone-1 demo flow. DATABASE_URL must
point at the Supabase Session pooler (see repo-root .env, git-ignored).
Supabase API keys
(SUPABASE_URL / SUPABASE_PUBLISHABLE_KEY / SUPABASE_SECRET_KEY) are read from
the git-ignored repo-root .env for future API/auth use; the SQLAlchemy engine
connects over the Postgres wire protocol via DATABASE_URL, never via API keys.
Never log or commit those key values.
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

DEFAULT_URL = (
    "postgresql+psycopg://postgres.YOUR_PROJECT_REF:YOUR_DB_PASSWORD"
    "@aws-0-YOUR_REGION.pooler.supabase.com:5432/postgres"
)


def _normalise_url(url: str) -> str:
    """Accept postgres:// / postgresql:// (e.g. hosted providers) and use psycopg v3."""
    if url.startswith("postgres://"):
        url = "postgresql://" + url[len("postgres://"):]
    if url.startswith("postgresql://"):
        url = "postgresql+psycopg://" + url[len("postgresql://"):]
    return url


DATABASE_URL = _normalise_url(os.getenv("DATABASE_URL", DEFAULT_URL))

# Supabase API settings from .env (not used by the SQLAlchemy engine; keep secret).
SUPABASE_URL = os.getenv("SUPABASE_URL", "")
SUPABASE_PUBLISHABLE_KEY = os.getenv("SUPABASE_PUBLISHABLE_KEY", "")
SUPABASE_SECRET_KEY = os.getenv("SUPABASE_SECRET_KEY", "")

# Supabase's transaction pooler (port 6543) does not support prepared statements.
_connect_args = {"prepare_threshold": None} if "pooler.supabase.com" in DATABASE_URL else {}
engine = create_engine(DATABASE_URL, pool_pre_ping=True, future=True, connect_args=_connect_args)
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
