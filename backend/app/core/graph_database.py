"""Neo4j connection handling (local Docker graph store).

Neo4j mirrors the Supabase PostgreSQL graph of accounts/transfers for graph
queries; PostgreSQL remains the record of truth and NetworkX still does the
batch intelligence pipeline. Connection settings come from the repo-root
.env (NEO4J_URI / NEO4J_USER / NEO4J_PASSWORD / NEO4J_DATABASE, git-ignored);
defaults target the local docker-compose service. Nothing here raises at
import time — if Neo4j (or the driver) is unavailable the API keeps working
and simply reports it in /api/health.
"""
from __future__ import annotations

import logging
import os
from pathlib import Path

logger = logging.getLogger(__name__)

# Load repo-root .env if python-dotenv is installed (same pattern as database.py).
try:
    from dotenv import load_dotenv

    load_dotenv(Path(__file__).resolve().parents[3] / ".env")
except Exception:  # pragma: no cover - dotenv is optional at runtime
    pass

NEO4J_URI = os.getenv("NEO4J_URI", "bolt://localhost:7687")
NEO4J_USER = os.getenv("NEO4J_USER", "neo4j")
NEO4J_PASSWORD = os.getenv("NEO4J_PASSWORD", "")
NEO4J_DATABASE = os.getenv("NEO4J_DATABASE", "neo4j")


def get_driver():
    """Create a Neo4j driver (lazy import so a missing driver never breaks the API)."""
    from neo4j import GraphDatabase

    return GraphDatabase.driver(
        NEO4J_URI,
        auth=(NEO4J_USER, NEO4J_PASSWORD),
        connection_timeout=10.0,
    )


def neo4j_status() -> bool:
    """True if Neo4j answers a connectivity check. Never raises."""
    try:
        with get_driver() as driver:
            driver.verify_connectivity()
        return True
    except Exception as exc:  # driver missing, container down, bad auth, ...
        logger.warning("Neo4j unavailable (%s)", type(exc).__name__)
        return False
