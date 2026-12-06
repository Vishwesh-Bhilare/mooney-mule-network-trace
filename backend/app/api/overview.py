"""Frontend-facing summaries. Computed in SQL from PostgreSQL (no analysis restore / graph rebuild)."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import distinct, func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from backend.app.core.database import get_db
from backend.app.models.tables import (
    Account, AccountFeature, Analysis, Dataset, NetworkAlert, NetworkMember, Transaction,
)

router = APIRouter(prefix="/api", tags=["overview"])
HIGH, REVIEW = 70.0, 50.0  # same cut-offs as the viewer colours (red / amber)


def _iso(d):
    return d.isoformat() if d else None


@router.get("/analyses")
def analyses(limit: int = Query(25, ge=1, le=200), db: Session = Depends(get_db)):
    try:
        rows = db.execute(select(Analysis, Dataset.filename).join(Dataset, Dataset.id == Analysis.dataset_id)
                          .order_by(Analysis.created_at.desc()).limit(limit)).all()
    except SQLAlchemyError:
        raise HTTPException(503, "PostgreSQL unavailable")
    return [{"analysis_id": a.id, "dataset_id": a.dataset_id, "filename": fn, "status": a.status,
             "networks": a.network_count, "created_at": _iso(a.created_at), "finished_at": _iso(a.finished_at)}
            for a, fn in rows]


@router.get("/overview")
def overview(analysis_id: str, db: Session = Depends(get_db)):
    try:
        a = db.get(Analysis, analysis_id)
        if a is None:
            raise HTTPException(404, "unknown analysis_id (is it persisted in PostgreSQL?)")
        ds, risk = a.dataset_id, AccountFeature.risk
        n_tx, vol, t0, t1 = db.execute(select(
            func.count(Transaction.id), func.coalesce(func.sum(Transaction.amount), 0),
            func.min(Transaction.timestamp), func.max(Transaction.timestamp)).where(Transaction.dataset_id == ds)).one()
        n_acc = db.scalar(select(func.count()).select_from(Account).where(Account.dataset_id == ds))
        scored = (AccountFeature.analysis_id == analysis_id)
        high = db.scalar(select(func.count()).select_from(AccountFeature).where(scored, risk >= HIGH))
        review = db.scalar(select(func.count()).select_from(AccountFeature).where(scored, risk >= REVIEW))
        b = func.floor(risk / 10).label("b")
        hist = [0] * 10
        for bucket, c in db.execute(select(b, func.count()).where(scored, risk.is_not(None)).group_by("b")).all():
            hist[min(int(bucket), 9)] += c
        in_nets = db.scalar(select(func.count(distinct(NetworkMember.account_id))).select_from(NetworkMember)
                            .join(NetworkAlert, NetworkAlert.id == NetworkMember.network_alert_id)
                            .where(NetworkAlert.analysis_id == analysis_id))
        nets = db.scalars(select(NetworkAlert).where(NetworkAlert.analysis_id == analysis_id)
                          .order_by(NetworkAlert.risk.desc()).limit(5)).all()
        top = db.execute(select(AccountFeature.account_id, risk).where(scored, risk.is_not(None))
                         .order_by(risk.desc()).limit(5)).all()
        day = func.date_trunc("day", Transaction.timestamp).label("d")
        daily = db.execute(select(day, func.count(), func.sum(Transaction.amount))
                           .where(Transaction.dataset_id == ds).group_by("d").order_by("d")).all()
    except SQLAlchemyError:
        raise HTTPException(503, "PostgreSQL unavailable")
    return {
        "analysis_id": analysis_id, "dataset_id": ds, "status": a.status,
        "transactions": n_tx, "total_volume": float(vol), "first_tx": _iso(t0), "last_tx": _iso(t1),
        "accounts": n_acc, "networks": a.network_count, "accounts_in_networks": in_nets,
        "high_priority_accounts": high, "review_accounts": review,
        "thresholds": {"high_priority": HIGH, "review": REVIEW},
        "risk_histogram": [{"range": f"{i * 10}-{i * 10 + 10}", "accounts": n} for i, n in enumerate(hist)],
        "top_networks": [{"network_id": n.network_id, "size": n.size, "risk": round(n.risk, 2),
                          "coordination": None if n.coordination is None else round(n.coordination, 1)} for n in nets],
        "top_accounts": [{"account_id": x, "risk": round(float(r), 2)} for x, r in top],
        "daily_activity": [{"date": d.date().isoformat(), "transactions": c, "volume": float(v or 0)} for d, c, v in daily],
        "note": "Scores rank accounts for analyst review; they are not findings of wrongdoing.",
    }
