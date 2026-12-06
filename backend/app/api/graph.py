"""Cypher-backed graph endpoints (Neo4j mirror). Dataset-scoped; load data with ./run.sh neo4j-load."""
from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query
from neo4j import Query as CypherQuery

from backend.app.core.graph_database import NEO4J_DATABASE, get_driver

router = APIRouter(prefix="/api/graph", tags=["graph (neo4j)"])
_driver = None

# consecutive transfers must be time-ordered and within $gap seconds; no repeated accounts
_ORDERED = "all(i IN range(0, size(rs) - 2) WHERE rs[i+1].t >= rs[i].t AND rs[i+1].t - rs[i].t <= $gap)"
_SIMPLE = "all(i IN range(0, size(ns) - 1) WHERE NOT ns[i] IN ns[i+1..])"
_XFER = ("{transaction_id: r.transaction_id, source: startNode(r).account_id, target: endNode(r).account_id, "
         "amount: r.amount, timestamp: toString(r.timestamp), t: r.t}")


def _run(cypher: str, timeout: float = 15, **params) -> list[dict]:
    global _driver
    try:
        if _driver is None:
            _driver = get_driver()
        with _driver.session(database=NEO4J_DATABASE) as s:
            return [r.data() for r in s.run(CypherQuery(cypher, timeout=timeout), **params)]
    except Exception as exc:
        msg = f"{type(exc).__name__}: {str(exc).splitlines()[0][:140] if str(exc) else ''}"
        slow = "timeout" in msg.lower() or "terminated" in msg.lower()
        raise HTTPException(504 if slow else 503, f"Neo4j query failed ({msg})")


def _require_account(d: str, acct: str) -> None:
    if not _run("MATCH (a:Account {dataset_id:$d, account_id:$a}) RETURN 1 AS ok", d=d, a=acct):
        raise HTTPException(404, "unknown account in this dataset")


@router.get("/datasets")
def datasets():
    return _run("MATCH (a:Account) RETURN a.dataset_id AS dataset_id, count(a) AS accounts ORDER BY dataset_id")


@router.get("/alerts")
def alerts(dataset_id: str, limit: int = Query(25, ge=1, le=500)):
    return _run("""
        MATCH (a:Account {dataset_id:$d}) WHERE a.risk IS NOT NULL
        RETURN a.account_id AS account, a.risk AS risk,
               {Sg: a.sg, Sb: a.sb, St: a.st, Sf: a.sf} AS components,
               a.community AS community, a.ev_depth AS ev_depth,
               [(a)-[:IN_NETWORK]->(n:Network) | n.network_id] AS networks
        ORDER BY risk DESC LIMIT $limit""", d=dataset_id, limit=limit)


@router.get("/networks")
def networks(dataset_id: str, analysis_id: str | None = None):
    return _run("""
        MATCH (n:Network {dataset_id:$d}) WHERE $aid IS NULL OR n.analysis_id = $aid
        RETURN n.analysis_id AS analysis_id, n.network_id AS network_id, n.size AS size, n.risk AS risk,
               n.mean_risk AS mean_risk, n.p90_risk AS p90_risk, n.coordination AS coordination,
               n.internal_volume AS internal_volume
        ORDER BY risk DESC""", d=dataset_id, aid=analysis_id)


@router.get("/networks/{network_id}")
def network(network_id: str, dataset_id: str, analysis_id: str | None = None):
    head = _run("""
        MATCH (n:Network {dataset_id:$d, network_id:$nid}) WHERE $aid IS NULL OR n.analysis_id = $aid
        RETURN n.analysis_id AS analysis_id, n.network_id AS network_id, n.size AS size, n.risk AS risk,
               n.mean_risk AS mean_risk, n.p90_risk AS p90_risk, n.coordination AS coordination,
               n.internal_volume AS internal_volume
        LIMIT 1""", d=dataset_id, nid=network_id, aid=analysis_id)
    if not head:
        raise HTTPException(404, "unknown network")
    aid = head[0]["analysis_id"]
    members = _run("""
        MATCH (a:Account)-[:IN_NETWORK]->(:Network {dataset_id:$d, analysis_id:$aid, network_id:$nid})
        RETURN a.account_id AS account, a.risk AS risk, a.sg AS Sg, a.sb AS Sb, a.st AS St, a.sf AS Sf,
               a.ev_depth AS ev_depth, a.in_temporal_cycle AS in_temporal_cycle
        ORDER BY risk DESC""", d=dataset_id, aid=aid, nid=network_id)
    edges = _run("""
        MATCH (n:Network {dataset_id:$d, analysis_id:$aid, network_id:$nid})<-[:IN_NETWORK]-(s:Account)
        MATCH (s)-[r:TRANSFER]->(x:Account)-[:IN_NETWORK]->(n)
        RETURN s.account_id AS source, x.account_id AS target, count(r) AS count, sum(r.amount) AS amount,
               collect(r.transaction_id) AS transaction_ids""", d=dataset_id, aid=aid, nid=network_id)
    return {**head[0], "accounts": members, "edges": edges,
            "caveat": "Observed transfer patterns; not proof of wrongdoing."}


@router.get("/accounts/{acct}/neighbors")
def neighbors(acct: str, dataset_id: str, limit: int = Query(50, ge=1, le=500)):
    _require_account(dataset_id, acct)
    out = {}
    for key, pat in (("out", "(a)-[r:TRANSFER]->(b:Account)"), ("in", "(a)<-[r:TRANSFER]-(b:Account)")):
        out[key] = _run(f"""
            MATCH (a:Account {{dataset_id:$d, account_id:$acct}}) MATCH {pat}
            RETURN b.account_id AS account, b.risk AS risk, count(r) AS transfers, sum(r.amount) AS amount,
                   min(r.t) AS first_t, max(r.t) AS last_t, collect(r.transaction_id)[0..20] AS transaction_ids
            ORDER BY amount DESC LIMIT $limit""", d=dataset_id, acct=acct, limit=limit)
    return {"account": acct, **out}


@router.get("/accounts/{acct}/expand")
def expand(acct: str, dataset_id: str, hops: int = Query(2, ge=1, le=3), min_risk: float = 0.0,
           limit: int = Query(200, ge=1, le=1000)):
    """Accounts within N undirected transfer hops, ranked by hop distance then risk."""
    _require_account(dataset_id, acct)
    rows = _run(f"""
        MATCH p = (a:Account {{dataset_id:$d, account_id:$acct}})-[:TRANSFER*1..{hops}]-(b:Account)
        WHERE b <> a AND coalesce(b.risk, 0) >= $min_risk
        RETURN b.account_id AS account, b.risk AS risk, min(length(p)) AS hops
        ORDER BY hops, risk DESC LIMIT $limit""", timeout=30, d=dataset_id, acct=acct, min_risk=min_risk, limit=limit)
    return {"account": acct, "max_hops": hops, "count": len(rows), "neighbors": rows}


@router.get("/paths")
def paths(dataset_id: str, source: str, target: str, max_hops: int = Query(4, ge=1, le=5),
          max_gap_h: float = Query(24, gt=0), limit: int = Query(20, ge=1, le=100)):
    """Observed time-ordered transfer sequences (each hop starts after the previous, within max_gap_h)."""
    _require_account(dataset_id, source)
    _require_account(dataset_id, target)
    rows = _run(f"""
        MATCH (s:Account {{dataset_id:$d, account_id:$src}}), (x:Account {{dataset_id:$d, account_id:$dst}})
        MATCH p = (s)-[rs:TRANSFER*1..{max_hops}]->(x)
        WITH p, rs, nodes(p) AS ns
        WHERE {_ORDERED} AND {_SIMPLE}
        RETURN length(p) AS hops, (rs[-1].t - rs[0].t) / 3600.0 AS total_hours,
               [r IN rs | {_XFER}] AS transfers
        ORDER BY hops, total_hours LIMIT $limit""", timeout=30, d=dataset_id, src=source, dst=target,
               gap=max_gap_h * 3600.0, limit=limit)
    return {"note": "Observed time-ordered transfer sequences, not fund attribution.", "paths": rows}


@router.get("/cycles")
def cycles(dataset_id: str, min_len: int = Query(3, ge=2, le=6), max_len: int = Query(6, ge=2, le=6),
           max_gap_h: float = Query(24, gt=0), limit: int = Query(50, ge=1, le=200)):
    """Time-ordered transfer cycles among accounts flagged in_temporal_cycle."""
    rows = _run(f"""
        MATCH (a:Account {{dataset_id:$d}}) WHERE a.in_temporal_cycle = true
        MATCH p = (a)-[rs:TRANSFER*{min_len}..{max_len}]->(a)
        WHERE all(n IN nodes(p) WHERE n.in_temporal_cycle = true)
        WITH p, rs, nodes(p)[0..-1] AS ns
        WHERE {_ORDERED} AND {_SIMPLE}
        RETURN [n IN ns | n.account_id] AS accounts, length(p) AS hops,
               (rs[-1].t - rs[0].t) / 3600.0 AS total_hours,
               [r IN rs | r.transaction_id] AS transaction_ids,
               [r IN rs | r.amount] AS amounts""", timeout=30, d=dataset_id, gap=max_gap_h * 3600.0)
    best: dict = {}
    for r in rows:  # one cycle is found from every start account and every round: keep one per account set
        k = frozenset(r["accounts"])
        e = best.get(k)
        if e is None:
            best[k] = {**r, "instances": 1}
        else:
            e["instances"] += 1
            if r["total_hours"] < e["total_hours"]:  # keep the fastest traversal as the representative
                e.update({f: r[f] for f in ("accounts", "hops", "total_hours", "transaction_ids", "amounts")})
    out = sorted(best.values(), key=lambda r: (-r["hops"], r["total_hours"]))
    return {"note": "Observed transfer cycles, not proof of wrongdoing.", "cycles": out[:limit]}
