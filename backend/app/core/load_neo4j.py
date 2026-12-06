"""Load a dataset (and optionally its analysis) into Neo4j.

Usage (from repo root):

    ./run.sh neo4j-up        # start local Neo4j first (docker-compose.yml)
    python -m backend.app.core.load_neo4j                         # local synthetic CSV + pipeline analysis
    python -m backend.app.core.load_neo4j --csv PATH --no-analyse # raw graph only, no scores/networks
    python -m backend.app.core.load_neo4j --dataset-id <id> [--analysis-id <id>]
        # from Supabase PostgreSQL (latest analysis for the dataset if --analysis-id omitted)

Neo4j is a mirror for graph queries; Supabase stays the record of truth.
The load replaces any existing Neo4j graph for the same dataset_id.
Browser: http://localhost:7474  (NEO4J_USER / NEO4J_PASSWORD from .env)
"""
from __future__ import annotations

import argparse
from pathlib import Path

import pandas as pd

from backend.app.core.graph_database import NEO4J_DATABASE, get_driver
from backend.app.services.graph_persistence import load_graph


def _csv_meta(csv_path: Path) -> dict[str, dict] | None:
    """Account type/created_at from a sibling accounts.csv, if present (synthetic data only)."""
    sibling = csv_path.parent / "accounts.csv"
    if not sibling.exists() or "account_type" not in pd.read_csv(sibling, nrows=0).columns:
        return None
    acc = pd.read_csv(sibling)
    meta = {}
    for r in acc.itertuples(index=False):
        entry = {"account_type": str(r.account_type)}
        if hasattr(r, "created_at") and str(getattr(r, "created_at")) != "nan":
            entry["created_at"] = pd.Timestamp(r.created_at)
        meta[str(r.account_id)] = entry
    return meta


def _from_supabase(dataset_id: str, analysis_id: str | None):
    from sqlalchemy import select

    from backend.app.core.database import SessionLocal
    from backend.app.models.tables import Analysis
    from backend.app.services import persistence

    with SessionLocal() as db:
        if analysis_id is None:
            analysis_id = db.scalar(
                select(Analysis.id).where(Analysis.dataset_id == dataset_id)
                .order_by(Analysis.finished_at.desc()).limit(1))
        loaded = persistence.load_analysis(db, analysis_id) if analysis_id else None
        if loaded is not None:
            return loaded["tx"], loaded["res"], analysis_id
        ds = persistence.load_dataset(db, dataset_id)
        if ds is None:
            raise SystemExit(f"dataset {dataset_id} not found in Supabase — upload it first "
                             "(./run.sh test or the API), or use --csv")
        return ds["tx"], None, analysis_id or "supabase"


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--csv", default="datasets/processed/synthetic_v1/transactions.csv",
                    help="transactions CSV (used when --dataset-id is omitted)")
    ap.add_argument("--dataset-id", default=None,
                    help="load this Supabase dataset instead of the CSV")
    ap.add_argument("--dataset-label", default=None,
                    help="Neo4j dataset_id for CSV loads (default: CSV parent folder name)")
    ap.add_argument("--analysis-id", default=None, help="Supabase analysis to attach scores/networks")
    ap.add_argument("--no-analyse", action="store_true",
                    help="CSV mode: load the raw transfer graph only (no TAMR scores/networks)")
    args = ap.parse_args()

    account_meta = None
    if args.dataset_id:
        dataset_id = args.dataset_id
        tx, res, analysis_id = _from_supabase(dataset_id, args.analysis_id)
    else:
        csv_path = Path(args.csv)
        if not csv_path.exists():
            raise SystemExit(f"{csv_path} not found — run ./run.sh data first")
        from intelligence.ingestion.loader import normalise

        tx, _report = normalise(pd.read_csv(csv_path))
        dataset_id = args.dataset_label or csv_path.parent.name
        analysis_id = f"{dataset_id}-local-analysis"
        account_meta = _csv_meta(csv_path)
        res = None
        if not args.no_analyse:
            from intelligence.pipeline import run as run_pipeline

            res = run_pipeline(tx)

    with get_driver() as driver:
        counts = load_graph(driver, dataset_id, tx, res=res, analysis_id=analysis_id,
                            account_meta=account_meta)

    print(f"Neo4j [{NEO4J_DATABASE}] dataset={dataset_id} analysis={analysis_id}: "
          f"{counts['accounts']} accounts, {counts['transfers']} transfers, "
          f"{counts['networks']} networks, {counts['network_members']} network members")
    assert counts["accounts"] > 0 and counts["transfers"] == len(tx), counts
    print("Browser: http://localhost:7474 — try:",
          "MATCH (a:Account {dataset_id: $dataset_id}) RETURN a.account_id, a.risk ORDER BY a.risk DESC LIMIT 10")


if __name__ == "__main__":
    main()
