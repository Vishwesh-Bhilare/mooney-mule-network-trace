"""Load the account/transfer graph into Neo4j.

Schema (per docs/architecture.md §4, scoped by dataset so multiple uploads
can coexist — the same ACC-id in two datasets is two different accounts):

    (:Account {dataset_id, account_id, account_type, created_at,
               first_seen, last_seen,             # from the transactions
               risk, sg, sb, st, sf,               # from the analysis, if any
               community, community_size, ev_depth, in_temporal_cycle})
    (:Account)-[:TRANSFER {dataset_id, transaction_id, amount,
                           timestamp, t, transaction_type, channel}]->(:Account)
    (:Account)-[:IN_NETWORK {risk}]->(:Network {dataset_id, analysis_id,
                              network_id, size, risk, mean_risk, p90_risk,
                              coordination, internal_volume})

Loads are **replace-per-dataset**: existing nodes for that dataset_id are
deleted first, so re-running `./run.sh neo4j-load` is idempotent. Source
data is a normalised transactions DataFrame (same shape the pipeline uses);
pass the pipeline result dict as `res` to also write TAMR scores/networks.
Writes are batched UNWIND statements, never one query per transaction.
"""
from __future__ import annotations

import logging

import pandas as pd

from backend.app.core.graph_database import NEO4J_DATABASE

logger = logging.getLogger(__name__)

_BATCH = 2000

_SCHEMA = [
    # Composite uniqueness: an account is unique within (dataset, account_id),
    # a detected network within (dataset, analysis, network_id).
    "CREATE CONSTRAINT account_dataset_account IF NOT EXISTS "
    "FOR (a:Account) REQUIRE (a.dataset_id, a.account_id) IS UNIQUE",
    "CREATE CONSTRAINT network_dataset_analysis_network IF NOT EXISTS "
    "FOR (n:Network) REQUIRE (n.dataset_id, n.analysis_id, n.network_id) IS UNIQUE",
    # Supports "top risk accounts" graph queries.
    "CREATE INDEX account_risk IF NOT EXISTS FOR (a:Account) ON (a.risk)",
    "CREATE INDEX transfer_timestamp IF NOT EXISTS FOR ()-[r:TRANSFER]-() ON (r.t)",
]


def _v(v):
    """Clean a value for Neo4j: drop None/NaN, unbox numpy scalars, normalise datetimes."""
    if v is None:
        return None
    if isinstance(v, bool):
        return v
    try:
        if pd.isna(v):
            return None
    except (TypeError, ValueError):
        pass
    if hasattr(v, "item"):  # numpy scalar
        v = v.item()
    if isinstance(v, pd.Timestamp):
        v = v.round("us").to_pydatetime()  # Neo4j/pydatetime are microsecond-precision
    if hasattr(v, "tzinfo") and getattr(v, "tzinfo") is not None:
        v = v.replace(tzinfo=None)  # store naive UTC; `t` (epoch s) is the queryable twin
    return v


def _props(**kw) -> dict:
    out = {}
    for k, raw in kw.items():
        cleaned = _v(raw)
        if cleaned is not None:
            out[k] = cleaned
    return out


def _run(session, cypher: str, **params):
    return list(session.run(cypher, **params))  # consume eagerly so writes complete


def _chunks(rows: list[dict], n: int = _BATCH):
    for i in range(0, len(rows), n):
        yield rows[i:i + n]


def ensure_schema(session) -> None:
    for stmt in _SCHEMA:
        _run(session, stmt)


def clear_dataset(session, dataset_id: str) -> None:
    _run(session, "MATCH (a:Account {dataset_id: $d}) DETACH DELETE a", d=dataset_id)
    _run(session, "MATCH (n:Network {dataset_id: $d}) DETACH DELETE n", d=dataset_id)


def _account_rows(dataset_id: str, tx: pd.DataFrame, res: dict | None,
                  account_meta: dict[str, dict] | None) -> list[dict]:
    scores = res["scores"] if res else None
    ev_depth = (res or {}).get("ev_depth") or {}
    cycle_accounts = set((res or {}).get("ev_cycle") or {})

    first_seen: dict[str, object] = {}
    for col in ("source_account", "destination_account"):
        for acct, ts in tx.groupby(col)["timestamp"].min().items():
            if str(acct) not in first_seen or ts < first_seen[str(acct)]:
                first_seen[str(acct)] = ts
    last_seen: dict[str, object] = {}
    for col in ("source_account", "destination_account"):
        for acct, ts in tx.groupby(col)["timestamp"].max().items():
            if str(acct) not in last_seen or ts > last_seen[str(acct)]:
                last_seen[str(acct)] = ts

    account_ids = set(first_seen)
    if scores is not None:
        account_ids |= {str(a) for a in scores.index}
    if account_meta:
        account_ids |= set(account_meta)

    rows = []
    for acct in sorted(account_ids):
        props = _props(
            dataset_id=dataset_id, account_id=acct,
            first_seen=first_seen.get(acct), last_seen=last_seen.get(acct),
            **(account_meta or {}).get(acct, {}),
        )
        if scores is not None and acct in scores.index:
            r = scores.loc[acct]
            props.update(_props(
                risk=r.get("R"), sg=r.get("Sg"), sb=r.get("Sb"), st=r.get("St"), sf=r.get("Sf"),
                community=r.get("community"), community_size=r.get("community_size"),
                ev_depth=ev_depth.get(acct),
                in_temporal_cycle=True if acct in cycle_accounts else r.get("in_temporal_cycle"),
            ))
        rows.append({"dataset_id": dataset_id, "account_id": acct, "props": props})
    return rows


def load_graph(driver, dataset_id: str, tx: pd.DataFrame, res: dict | None = None,
               analysis_id: str | None = None,
               account_meta: dict[str, dict] | None = None) -> dict:
    """Replace the Neo4j graph for `dataset_id` with tx (+ optional pipeline result).

    Returns the verified node/relationship counts read back from Neo4j.
    """
    analysis_id = analysis_id or "local-pipeline"
    networks = (res or {}).get("networks") or []
    scores = (res or {}).get("scores")
    member_rows = [
        {"dataset_id": dataset_id, "analysis_id": analysis_id, "network_id": n["network_id"],
         "account_id": str(m),
         "props": _props(risk=float(scores.loc[m, "R"]) if scores is not None and m in scores.index else None)}
        for n in networks for m in n["members"]
    ]

    with driver.session(database=NEO4J_DATABASE) as session:
        ensure_schema(session)
        clear_dataset(session, dataset_id)

        for chunk in _chunks(_account_rows(dataset_id, tx, res, account_meta)):
            _run(session, """
                UNWIND $rows AS row
                MERGE (a:Account {dataset_id: row.dataset_id, account_id: row.account_id})
                SET a += row.props
            """, rows=chunk)

        tx_rows = [{
            "source_account": str(r.source_account), "destination_account": str(r.destination_account),
            "transaction_id": str(r.transaction_id),
            "props": _props(
                dataset_id=dataset_id, transaction_id=str(r.transaction_id),
                amount=float(r.amount), timestamp=r.timestamp, t=float(getattr(r, "t", 0.0)),
                transaction_type=str(getattr(r, "transaction_type", "TRANSFER")),
                channel=str(getattr(r, "channel", "UNKNOWN")),
                label=None if "label" not in tx.columns else r.label,
            ),
        } for r in tx.itertuples(index=False)]
        for chunk in _chunks(tx_rows):
            _run(session, """
                UNWIND $rows AS row
                MATCH (s:Account {dataset_id: $dataset_id, account_id: row.source_account})
                MATCH (d:Account {dataset_id: $dataset_id, account_id: row.destination_account})
                MERGE (s)-[rel:TRANSFER {transaction_id: row.transaction_id}]->(d)
                SET rel += row.props
            """, rows=chunk, dataset_id=dataset_id)

        if networks:
            net_rows = [{
                "dataset_id": dataset_id, "analysis_id": analysis_id, "network_id": n["network_id"],
                "props": _props(
                    dataset_id=dataset_id, analysis_id=analysis_id, network_id=n["network_id"],
                    size=int(n["size"]), risk=float(n["risk"]), mean_risk=float(n["mean_risk"]),
                    p90_risk=float(n["p90_risk"]), coordination=float(n["coordination"]),
                    internal_volume=float(n["internal_volume"]),
                ),
            } for n in networks]
            for chunk in _chunks(net_rows):
                _run(session, """
                    UNWIND $rows AS row
                    MERGE (n:Network {dataset_id: row.dataset_id, analysis_id: row.analysis_id,
                                       network_id: row.network_id})
                    SET n += row.props
                """, rows=chunk)
            for chunk in _chunks(member_rows):
                _run(session, """
                    UNWIND $rows AS row
                    MATCH (a:Account {dataset_id: row.dataset_id, account_id: row.account_id})
                    MATCH (n:Network {dataset_id: row.dataset_id, analysis_id: row.analysis_id,
                                       network_id: row.network_id})
                    MERGE (a)-[rel:IN_NETWORK]->(n)
                    SET rel += row.props
                """, rows=chunk)

        return dataset_counts(session, dataset_id)


def dataset_counts(session, dataset_id: str) -> dict:
    """Counts read back from Neo4j for one dataset (post-load verification)."""
    def n(cypher: str) -> int:
        return int(_run(session, cypher, d=dataset_id)[0]["n"])

    return {
        "accounts": n("MATCH (a:Account {dataset_id: $d}) RETURN count(a) AS n"),
        "transfers": n("MATCH (:Account {dataset_id: $d})-[r:TRANSFER]->() RETURN count(r) AS n"),
        "networks": n("MATCH (net:Network {dataset_id: $d}) RETURN count(net) AS n"),
        "network_members": n("MATCH (:Account {dataset_id: $d})-[:IN_NETWORK]->() RETURN count(*) AS n"),
    }
