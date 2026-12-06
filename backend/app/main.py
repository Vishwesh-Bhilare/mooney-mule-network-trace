"""TRACE API (modular monolith). Milestone-1 storage is in-memory; PostgreSQL/Neo4j are not wired yet."""
from __future__ import annotations

import io
import uuid

import pandas as pd
from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel

from intelligence.ingestion.loader import ValidationError, normalise
from intelligence.pipeline import run as run_pipeline
from intelligence.temporal.paths import find_paths

app = FastAPI(title="TRACE API", version="0.1.0",
              description="Analyst-support system. Scores rank accounts for review; they are not findings of wrongdoing.")
DATASETS: dict[str, dict] = {}
ANALYSES: dict[str, dict] = {}


class RunRequest(BaseModel):
    dataset_id: str


def _analysis(aid: str) -> dict:
    a = ANALYSES.get(aid)
    if not a:
        raise HTTPException(404, "unknown analysis_id")
    return a


def _account_card(a, res, tx_by_acct=None):
    df = res["scores"]
    row = df.loc[a]
    return {"account_id": a, "risk": round(float(row.R), 2),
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
    return {"dataset_id": did, "validation": report}


@app.post("/api/analysis/run")
def run_analysis(req: RunRequest):
    d = DATASETS.get(req.dataset_id)
    if not d:
        raise HTTPException(404, "unknown dataset_id")
    aid = uuid.uuid4().hex[:8]
    res = run_pipeline(d["tx"])
    ANALYSES[aid] = {"status": "done", "dataset_id": req.dataset_id, "res": res, "tx": d["tx"]}
    return {"analysis_id": aid, "status": "done", "networks": len(res["networks"])}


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
    return {**{k: v for k, v in n.items() if k != "members"},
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


@app.get("/api/alerts")
def alerts(analysis_id: str, limit: int = 25):
    res = _analysis(analysis_id)["res"]
    top = res["scores"].sort_values("R", ascending=False).head(limit).index
    return [_account_card(a, res) for a in top]


@app.get("/")
def viewer():
    return FileResponse("frontend/viewer.html")
