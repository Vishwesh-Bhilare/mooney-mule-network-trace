"""TRACE API (modular monolith).

Storage: PostgreSQL (Supabase, DATABASE_URL) is the record of truth for uploads
and analysis results; an in-memory cache serves the current session and is
the fallback when Postgres is unreachable. Neo4j (local Docker) mirrors the
graph for graph queries — mirrored in a background task after every analysis
run (best-effort) or loaded explicitly via ./run.sh neo4j-load.
"""
from __future__ import annotations

import io
import logging
import os
import uuid

import pandas as pd
from fastapi import BackgroundTasks, FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel

from backend.app.core.database import SessionLocal, db_status, init_db
from backend.app.core.graph_database import get_driver, neo4j_status
from backend.app.services.graph_persistence import load_graph
from backend.app.api.graph import router as graph_router
from backend.app.api.cases import router as cases_router
from backend.app.api.overview import router as overview_router
from backend.app.api.admin import router as admin_router
from backend.app.api.accounts import router as accounts_router
from backend.app.api.evaluation import router as evaluation_router
from backend.app.api.simulation import router as simulation_router
from backend.app.api.masking import router as masking_router
from backend.app.services import persistence
from intelligence.ingestion.loader import ValidationError, normalise
from intelligence.pipeline import run as run_pipeline
from intelligence.risk.tamr import W as TAMR_WEIGHTS
from intelligence.route_tracking import track_route
from intelligence.temporal.paths import find_paths

logger = logging.getLogger(__name__)

app = FastAPI(title="TRACE API", version="0.1.0",
              description="Analyst-support system. Scores rank accounts for review; they are not findings of wrongdoing.")
DATASETS: dict[str, dict] = {}   # in-memory cache / fallback (PostgreSQL persists the same data)
ANALYSES: dict[str, dict] = {}
app.include_router(graph_router)
app.include_router(cases_router)
app.include_router(overview_router)
app.include_router(admin_router)
app.include_router(accounts_router)
app.include_router(evaluation_router)
app.include_router(simulation_router)
app.include_router(masking_router)
app.add_middleware(CORSMiddleware, allow_methods=["*"], allow_headers=["*"],
                   allow_origins=[o.strip() for o in os.getenv("CORS_ORIGINS", "http://localhost:3000,http://127.0.0.1:3000").split(",") if o.strip()])


_TABLES_ENSURED = False


def _short(exc: Exception) -> str:
    return f"{type(exc).__name__}: {str(exc).splitlines()[0][:140] if str(exc) else ''}"


@app.on_event("startup")
def _startup() -> None:
    """Create PostgreSQL tables if the DB is reachable; never block startup on it."""
    global _TABLES_ENSURED
    try:
        init_db()
        _TABLES_ENSURED = True
        logger.info("PostgreSQL ready (tables ensured)")
    except Exception as exc:
        logger.warning("PostgreSQL unavailable at startup (%s); in-memory fallback active", _short(exc))


def _persist(fn, *args) -> None:
    """Best-effort dual-write to PostgreSQL; failures are logged, not fatal."""
    global _TABLES_ENSURED
    try:
        if not _TABLES_ENSURED:  # e.g. TestClient without lifespan
            init_db()
            _TABLES_ENSURED = True
        with SessionLocal() as db:
            fn(db, *args)
    except Exception as exc:
        logger.warning("PostgreSQL persistence failed (%s); served from in-memory cache", _short(exc))


@app.get("/api/health")
def health():
    return {"status": "ok", "database": "postgresql" if db_status() else "unavailable (in-memory fallback)",
            "neo4j": "available" if neo4j_status() else "unavailable (optional graph mirror; see ./run.sh neo4j-up)"}


class RunRequest(BaseModel):
    dataset_id: str


def _from_db(loader, key: str):
    """Cache-miss fallback: rebuild from PostgreSQL so ids survive restarts."""
    try:
        with SessionLocal() as db:
            return loader(db, key)
    except Exception as exc:
        logger.warning("PostgreSQL restore of %s failed (%s)", key, _short(exc))
        return None


def _dataset(did: str) -> dict | None:
    d = DATASETS.get(did)
    if d is None:
        d = _from_db(persistence.load_dataset, did)
        if d is not None:
            DATASETS[did] = d
    return d


def _analysis(aid: str) -> dict:
    a = ANALYSES.get(aid)
    if a is None:
        a = _from_db(persistence.load_analysis, aid)
        if a is not None:
            ANALYSES[aid] = a
    if not a:
        raise HTTPException(404, "unknown analysis_id")
    return a


def _account_card(a, res, tx_by_acct=None):
    df = res["scores"]
    row = df.loc[a]
    return {"account_id": a, "risk": round(float(row.R), 2),
            "network_id": next((n["network_id"] for n in res.get("networks", [])
                                if a in n.get("members", [])), None),
            "weights": dict(TAMR_WEIGHTS),
            "components": {k: {"score": round(float(row[k]), 2), "weighted": round(float(row[f"c_{k}"]), 2)} for k in ("Sg", "Sb", "St", "Sf")},
            "factors": res["explain"](a), "chain_evidence_tx_ids": res["ev_path"].get(a, []), "cycle_evidence_tx_ids": res["ev_cycle"].get(a, []),
            "community": int(row.community) if pd.notna(row.community) else None}


@app.post("/api/data/upload")
async def upload(file: UploadFile = File(...)):
    try:
        df, report = normalise(pd.read_csv(io.BytesIO(await file.read())))
    except ValidationError as e:
        raise HTTPException(422, str(e))
    did = uuid.uuid4().hex[:8]
    DATASETS[did] = {"tx": df, "report": report}
    _persist(persistence.save_dataset, did, file.filename, df, report)
    return {"dataset_id": did, "validation": report}


def _mirror_graph(dataset_id: str, analysis_id: str, tx, res) -> None:
    """Background, best-effort Neo4j mirror (replace-per-dataset: latest analysis wins). Never fatal."""
    try:
        with get_driver() as driver:
            c = load_graph(driver, dataset_id, tx, res=res, analysis_id=analysis_id)
        logger.info("Neo4j mirrored dataset %s analysis %s: %s", dataset_id, analysis_id, c)
    except Exception as exc:
        logger.warning("Neo4j mirror failed (%s); PostgreSQL remains the record of truth", _short(exc))


@app.post("/api/analysis/run")
def run_analysis(req: RunRequest, background: BackgroundTasks):
    d = _dataset(req.dataset_id)   # in-memory cache, else restored from PostgreSQL
    if not d:
        raise HTTPException(404, "unknown dataset_id")
    aid = uuid.uuid4().hex[:8]
    res = run_pipeline(d["tx"])
    ANALYSES[aid] = {"status": "done", "dataset_id": req.dataset_id, "res": res, "tx": d["tx"]}
    _persist(persistence.save_analysis, aid, req.dataset_id, res)
    background.add_task(_mirror_graph, req.dataset_id, aid, d["tx"], res)
    return {"analysis_id": aid, "dataset_id": req.dataset_id, "status": "done", "networks": len(res["networks"]),
            "graph_mirror": "queued"}


@app.get("/api/analysis/status/{aid}")
def status(aid: str):
    return {"analysis_id": aid, "status": _analysis(aid)["status"]}


@app.get("/api/networks")
def networks(analysis_id: str):
    res = _analysis(analysis_id)["res"]
    return [{k: v for k, v in n.items() if k != "members"} | {"member_count": n["size"]} for n in res["networks"]]


@app.get("/api/networks/{nid}")
def network(nid: str, analysis_id: str):
    a = _analysis(analysis_id)
    res, tx = a["res"], a["tx"]
    n = next((n for n in res["networks"] if n["network_id"] == nid), None)
    if not n:
        raise HTTPException(404, "unknown network")
    m = set(n["members"])
    sub = tx[tx.source_account.isin(m) & tx.destination_account.isin(m)]
    edges = (sub.groupby(["source_account", "destination_account"]).agg(count=("amount", "size"), amount=("amount", "sum"),
             tx_ids=("transaction_id", list)).reset_index())
    ordered = sub.sort_values(["timestamp", "transaction_id"])
    return {**{k: v for k, v in n.items() if k != "members"},
            "transfers_truncated": len(ordered) > 1000,
            "transfers": [{"transaction_id": r.transaction_id, "source": r.source_account,
                           "destination": r.destination_account, "amount": float(r.amount),
                           "timestamp": str(r.timestamp)} for r in ordered.head(1000).itertuples()],
            "accounts": [_account_card(x, res) for x in sorted(m, key=lambda x: -res["scores"].R[x])],
            "edges": [{"source": r.source_account, "target": r.destination_account, "count": int(r.count), "amount": float(r.amount),
                       "transaction_ids": r.tx_ids} for r in edges.itertuples()],
            "caveat": "Observed transfer patterns; not proof of wrongdoing. Legitimate businesses can show similar structure."}


@app.get("/api/accounts/{acct}")
def account(acct: str, analysis_id: str):
    res = _analysis(analysis_id)["res"]
    if acct not in res["scores"].index:
        raise HTTPException(404, "unknown account")
    return _account_card(acct, res)


@app.get("/api/accounts/{acct}/neighbors")
def neighbors(acct: str, analysis_id: str):
    G = _analysis(analysis_id)["res"]["graph"]
    if acct not in G:
        raise HTTPException(404, "unknown account")
    return {"in": [{"account": u, **G[u][acct]} for u in G.predecessors(acct)], "out": [{"account": v, **G[acct][v]} for v in G.successors(acct)]}


@app.get("/api/paths")
def paths(analysis_id: str, source: str, target: str, max_hops: int = 5):
    tx = _analysis(analysis_id)["tx"]
    return {"note": "Observed time-ordered transfer sequences, not fund attribution.", "paths": find_paths(tx, source, target, max_hops=min(max_hops, 6))}


@app.get("/api/route/graph")
def route_graph(analysis_id: str, network_id: str | None = None, limit: int = 120):
    """Selectable account graph for the route tracker.

    With `network_id`: that detected network's accounts and internal transfers.
    Without: the highest-risk accounts (up to `limit`) and transfers among them.
    Every node is a bank account; edges are observed transfers in this analysis.
    """
    res = _analysis(analysis_id)["res"]
    tx = _analysis(analysis_id)["tx"]
    scores = res["scores"]
    if network_id:
        net = next((n for n in res.get("networks", []) if n["network_id"] == network_id), None)
        if not net:
            raise HTTPException(404, "unknown network")
        ids = list(net["members"])
        truncated = False
    else:
        ids = list(scores["R"].sort_values(ascending=False).head(max(1, min(limit, 300))).index)
        truncated = len(scores) > len(ids)
    idset = set(ids)
    sub = tx[tx.source_account.isin(idset) & tx.destination_account.isin(idset)]
    edges = (sub.groupby(["source_account", "destination_account"])
             .agg(count=("amount", "size"), amount=("amount", "sum")).reset_index())

    def _num(v):
        return None if v is None or (isinstance(v, float) and pd.isna(v)) else round(float(v), 1)

    nodes = []
    for a in ids:
        if a not in scores.index:
            continue
        r = scores.loc[a]
        nodes.append({"account_id": a, "risk": _num(r.get("R")) or 0.0,
                      "components": {k: _num(r.get(k)) for k in ("Sg", "Sb", "St", "Sf")},
                      "community": (int(r["community"]) if pd.notna(r.get("community")) else None)})
    return {"analysis_id": analysis_id, "network_id": network_id, "truncated": truncated,
            "total_accounts": int(len(scores)), "nodes": nodes,
            "edges": [{"source": r.source_account, "target": r.destination_account,
                       "count": int(r.count), "amount": float(r.amount)} for r in edges.itertuples()]}


class RouteTrackRequest(BaseModel):
    analysis_id: str
    path: list[str] | None = None
    source: str | None = None
    destination: str | None = None


@app.post("/api/route/track")
def route_track(req: RouteTrackRequest):
    """Track a selected route (explicit account path, or source -> destination)
    through an analysis: hops, per-account TAMR, upstream/downstream expansion
    and a money-mule route prediction. See intelligence/route_tracking.py."""
    a = _analysis(req.analysis_id)
    try:
        out = track_route(a["tx"], a["res"]["scores"], path=req.path,
                          source=req.source, destination=req.destination)
    except ValueError as e:
        raise HTTPException(422, str(e))
    return {"analysis_id": req.analysis_id, **out}


@app.get("/api/alerts")
def alerts(analysis_id: str, limit: int = 25):
    res = _analysis(analysis_id)["res"]
    top = res["scores"].sort_values("R", ascending=False).head(limit).index
    return [_account_card(a, res) for a in top]


@app.get("/")
def viewer():
    return FileResponse("frontend/viewer.html")
