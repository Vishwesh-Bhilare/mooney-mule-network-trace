"""Create PostgreSQL tables in Supabase. Usage (from repo root):

    python -m backend.app.core.init_db
    # or: ./run.sh db-init

DATABASE_URL (repo-root .env or environment) must point at the Supabase
Session pooler; there is no local database.
"""
from __future__ import annotations

from sqlalchemy import inspect

from backend.app.core.database import Base, engine, init_db


def main() -> None:
    init_db()
    tables = sorted(inspect(engine).get_table_names())
    print(f"PostgreSQL tables ready ({len(tables)}): {', '.join(tables)}")
    assert "transactions" in tables and "account_features" in tables


if __name__ == "__main__":
    main()
