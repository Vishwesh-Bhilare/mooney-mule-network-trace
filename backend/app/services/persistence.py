"""Persist uploads and pipeline results to PostgreSQL.

Dual-write layer (Milestone 2, first step): the API still serves from the
in-memory cache built in the same request, but every upload/analysis is also
written to Postgres so records survive a restart. Callers wrap these calls in
try/except — if Postgres is down the in-memory flow keeps working.
"""
from __future__ import annotations

import logging
from datetime import datetime, timezone
from decimal import Decimal

import pandas as pd
from sqlalchemy import insert, select
from sqlalchemy.orm import Session

from backend.app.models.tables import (
    Account,
    AccountFeature,
    Analysis,
    AuditLog,
    Dataset,
    Evidence,
    NetworkAlert,
    NetworkMember,
    Transaction,
)

logger = logging.getLogger(__name__)

# scores-DataFrame column -> account_features attribute (signals keep their names)
_FEATURE_COLS = [
    "in_n", "out_n", "in_sum", "out_sum", "in_mean", "out_mean", "in_std", "out_std",
    "in_cp", "out_cp", "in_vel", "out_vel", "io_ratio", "vol_ratio", "degree",
    "burst_1h", "burst_share", "fwd_frac", "fwd_n", "dwell_med_h", "betweenness", "degree_c",
]
_SIGNAL_COLS = {"Sg": "sg", "Sb": "sb", "St": "st", "Sf": "sf",
                "c_Sg": "c_sg", "c_Sb": "c_sb", "c_St": "c_st", "c_Sf": "c_sf", "R": "risk"}


def _f(v) -> float | None:
    return None if v is None or (not isinstance(v, (list, dict)) and pd.isna(v)) else float(v)


def _i(v) -> int | None:
    f = _f(v)
    return None if f is None else int(f)


def _ts(v) -> datetime:
    t = pd.Timestamp(v).round("us").to_pydatetime()  # python datetimes are microsecond-precision
    return t.replace(tzinfo=timezone.utc) if t.tzinfo is None else t


def _audit(db: Session, action: str, entity_type: str, entity_id: str, detail: dict | None = None) -> None:
    db.add(AuditLog(action=action, entity_type=entity_type, entity_id=str(entity_id), detail=detail))


def save_dataset(db: Session, dataset_id: str, filename: str | None, df: pd.DataFrame, report: dict) -> bool:
    """Insert dataset + its accounts + transactions. Idempotent per dataset_id."""
    if db.get(Dataset, dataset_id) is not None:
        logger.info("dataset %s already persisted, skipping", dataset_id)
        return False
    db.add(Dataset(id=dataset_id, filename=filename, validation_report=report))
    db.flush()  # bulk inserts below bypass unit-of-work ordering; dataset row must exist first

    # Accounts first (transactions have composite FKs to them): first/last seen per account.
    seen: dict[str, list] = {}
    for acct, grp in df.groupby("source_account"):
        seen.setdefault(str(acct), [grp["timestamp"].min(), grp["timestamp"].max()])
    for acct, grp in df.groupby("destination_account"):
        lo, hi = grp["timestamp"].min(), grp["timestamp"].max()
        if str(acct) in seen:
            seen[str(acct)][0] = min(seen[str(acct)][0], lo)
            seen[str(acct)][1] = max(seen[str(acct)][1], hi)
        else:
            seen[str(acct)] = [lo, hi]
    db.execute(insert(Account), [
        {"dataset_id": dataset_id, "account_id": a, "first_seen": _ts(lo), "last_seen": _ts(hi)}
        for a, (lo, hi) in seen.items()
    ])

    db.execute(insert(Transaction), [
        {
            "dataset_id": dataset_id,
            "transaction_id": str(r.transaction_id),
            "source_account": str(r.source_account),
            "destination_account": str(r.destination_account),
            "amount": Decimal(str(r.amount)),
            "timestamp": _ts(r.timestamp),
            "transaction_type": str(r.transaction_type),
            "channel": str(r.channel),
            "label": None if "label" not in df.columns or pd.isna(r.label) else str(r.label),
        }
        for r in df.itertuples(index=False)
    ])
    _audit(db, "dataset.upload", "dataset", dataset_id,
           {"filename": filename, "rows_out": report.get("rows_out")})
    db.commit()
    logger.info("persisted dataset %s (%d accounts, %d transactions)", dataset_id, len(seen), len(df))
    return True


def save_analysis(db: Session, analysis_id: str, dataset_id: str, res: dict) -> bool:
    """Insert analysis + account_features (TAMR) + networks/members + evidence. Idempotent."""
    if db.get(Analysis, analysis_id) is not None:
        logger.info("analysis %s already persisted, skipping", analysis_id)
        return False
    scores: pd.DataFrame = res["scores"]
    db.add(Analysis(id=analysis_id, dataset_id=dataset_id, status="done",
                    network_count=len(res["networks"]), finished_at=datetime.now(timezone.utc)))
    db.flush()

    feature_rows = []
    for acct, row in scores.iterrows():
        factors = res["explain"](acct)
        rec: dict = {"analysis_id": analysis_id, "account_id": str(acct),
                     "factors": list(factors), "ev_depth": _i(res["ev_depth"].get(acct)),
                     "community": _i(row.get("community")), "community_size": _i(row.get("community_size")),
                     "in_temporal_cycle": None if pd.isna(row.get("in_temporal_cycle")) else bool(row["in_temporal_cycle"])}
        for c in _FEATURE_COLS:
            rec[c] = _f(row.get(c))
        for col, attr in _SIGNAL_COLS.items():
            rec[attr] = _f(row.get(col))
        feature_rows.append(rec)
    db.execute(insert(AccountFeature), feature_rows)

    evidence_rows = []
    for acct, tx_ids in (res.get("ev_path") or {}).items():
        evidence_rows.append({"analysis_id": analysis_id, "account_id": str(acct),
                              "evidence_type": "chain", "tx_ids": [str(t) for t in tx_ids],
                              "detail": {"depth": res["ev_depth"].get(acct)}})
    for acct, tx_ids in (res.get("ev_cycle") or {}).items():
        evidence_rows.append({"analysis_id": analysis_id, "account_id": str(acct),
                              "evidence_type": "cycle", "tx_ids": [str(t) for t in tx_ids],
                              "detail": {"transfers": len(tx_ids)}})

    member_rows = []
    for n in res["networks"]:
        alert = NetworkAlert(analysis_id=analysis_id, network_id=n["network_id"], size=n["size"],
                             risk=float(n["risk"]), mean_risk=float(n["mean_risk"]),
                             p90_risk=float(n["p90_risk"]), coordination=float(n["coordination"]),
                             internal_volume=float(n["internal_volume"]))
        db.add(alert)
        db.flush()
        member_rows += [{"network_alert_id": alert.id, "account_id": str(m),
                         "risk": _f(scores.loc[m, "R"]) if m in scores.index else None}
                        for m in n["members"]]
    if member_rows:
        db.execute(insert(NetworkMember), member_rows)
    if evidence_rows:
        db.execute(insert(Evidence), evidence_rows)

    _audit(db, "analysis.run", "analysis", analysis_id,
           {"dataset_id": dataset_id, "networks": len(res["networks"]), "accounts": len(scores)})
    db.commit()
    logger.info("persisted analysis %s (%d features, %d networks, %d evidence rows)",
                analysis_id, len(feature_rows), len(res["networks"]), len(evidence_rows))
    return True


# ---------------------------------------------------------------------------
# Read path: rebuild the in-memory pipeline result from PostgreSQL so that
# dataset/analysis ids keep working after an API restart.
# ---------------------------------------------------------------------------
_TX_COLUMNS = ["transaction_id", "source_account", "destination_account", "amount",
               "timestamp", "transaction_type", "channel", "label"]


def _tx_dataframe(db: Session, dataset_id: str) -> pd.DataFrame:
    rows = db.scalars(select(Transaction).where(Transaction.dataset_id == dataset_id)
                      .order_by(Transaction.timestamp, Transaction.transaction_id)).all()
    df = pd.DataFrame([{
        "transaction_id": r.transaction_id, "source_account": r.source_account,
        "destination_account": r.destination_account, "amount": float(r.amount),
        "timestamp": r.timestamp, "transaction_type": r.transaction_type,
        "channel": r.channel, "label": r.label,
    } for r in rows], columns=_TX_COLUMNS)
    if len(df):
        df["timestamp"] = pd.to_datetime(df["timestamp"], utc=True).dt.tz_localize(None)
        df["t"] = (df["timestamp"] - pd.Timestamp("1970-01-01")) / pd.Timedelta(seconds=1)
    else:
        df["t"] = pd.Series(dtype=float)
    return df


def load_dataset(db: Session, dataset_id: str) -> dict | None:
    """Rebuild DATASETS[dataset_id] from PostgreSQL, or None if unknown."""
    ds = db.get(Dataset, dataset_id)
    if ds is None:
        return None
    return {"tx": _tx_dataframe(db, dataset_id), "report": ds.validation_report or {}}


def load_analysis(db: Session, analysis_id: str) -> dict | None:
    """Rebuild ANALYSES[analysis_id] (scores/networks/evidence/graph) from PostgreSQL."""
    analysis = db.get(Analysis, analysis_id)
    if analysis is None:
        return None
    from intelligence.graph.signals import build_graph

    tx = _tx_dataframe(db, analysis.dataset_id)
    feat_rows = db.scalars(select(AccountFeature)
                           .where(AccountFeature.analysis_id == analysis_id)).all()
    records, factors_map, ev_depth = [], {}, {}
    for r in feat_rows:
        rec = {c: getattr(r, c) for c in _FEATURE_COLS}
        rec.update({col: getattr(r, attr) for col, attr in _SIGNAL_COLS.items()})
        rec.update({"community": r.community, "community_size": r.community_size,
                    "in_temporal_cycle": r.in_temporal_cycle})
        rec["account_id"] = r.account_id
        records.append(rec)
        factors_map[r.account_id] = list(r.factors or [])
        if r.ev_depth is not None:
            ev_depth[r.account_id] = r.ev_depth
    scores = (pd.DataFrame.from_records(records).set_index("account_id")
              if records else pd.DataFrame(columns=list(_SIGNAL_COLS)))

    networks = []
    for a in db.scalars(select(NetworkAlert).where(NetworkAlert.analysis_id == analysis_id)
                        .order_by(NetworkAlert.network_id)).all():
        networks.append({"network_id": a.network_id, "size": a.size, "risk": a.risk,
                         "mean_risk": a.mean_risk, "p90_risk": a.p90_risk,
                         "coordination": a.coordination, "internal_volume": a.internal_volume,
                         "members": sorted(m.account_id for m in a.members)})

    ev_path, ev_cycle = {}, {}
    for e in db.scalars(select(Evidence).where(Evidence.analysis_id == analysis_id)).all():
        if e.evidence_type == "chain":
            ev_path[e.account_id] = list(e.tx_ids or [])
        elif e.evidence_type == "cycle":
            ev_cycle[e.account_id] = list(e.tx_ids or [])

    res = {"graph": build_graph(tx) if len(tx) else None, "scores": scores, "networks": networks,
           "ev_path": ev_path, "ev_cycle": ev_cycle, "ev_depth": ev_depth, "communities": {},
           "explain": lambda a, fm=factors_map: fm.get(str(a), [])}
    logger.info("restored analysis %s from PostgreSQL (%d accounts, %d networks)",
                analysis_id, len(scores), len(networks))
    return {"status": analysis.status, "dataset_id": analysis.dataset_id, "res": res, "tx": tx}
