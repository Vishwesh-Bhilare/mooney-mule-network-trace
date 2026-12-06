"""Create PostgreSQL tables. Usage (from repo root):

    ./run.sh db-up        # start local Postgres (Docker)
    python -m backend.app.core.init_db

DATABASE_URL (repo-root .env or environment) selects the target database;
the default is the local Docker Postgres on localhost:5432.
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
