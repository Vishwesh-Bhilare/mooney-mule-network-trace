"""Account transaction history (PostgreSQL-backed, like /api/overview).

Newest first, capped page. Totals are computed over the account's full
history in the dataset, not just the returned page.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, or_, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from backend.app.core.database import get_db
from backend.app.models.tables import Account, Analysis, Transaction

router = APIRouter(prefix="/api/accounts", tags=["accounts"])


def _iso(d):
    return d.isoformat() if d else None


@router.get("/{acct}/transactions")
def account_transactions(acct: str, analysis_id: str,
                         limit: int = Query(50, ge=1, le=200),
                         db: Session = Depends(get_db)):
    try:
        a = db.get(Analysis, analysis_id)
        if a is None:
            raise HTTPException(404, "unknown analysis_id (is it persisted in PostgreSQL?)")
        ds = a.dataset_id
        known = db.scalar(select(Account.account_id).where(
            Account.dataset_id == ds, Account.account_id == acct))
        if known is None:
            raise HTTPException(404, "unknown account in this dataset")
        involved = or_(Transaction.source_account == acct,
                       Transaction.destination_account == acct)
        rows = db.scalars(select(Transaction)
                          .where(Transaction.dataset_id == ds, involved)
                          .order_by(Transaction.timestamp.desc(),
                                    Transaction.transaction_id.desc())
                          .limit(limit)).all()

        def agg(col):
            n, vol = db.execute(select(func.count(), func.coalesce(func.sum(Transaction.amount), 0))
                                .where(Transaction.dataset_id == ds, col == acct)).one()
            return int(n), float(vol)

        in_n, in_vol = agg(Transaction.destination_account)
        out_n, out_vol = agg(Transaction.source_account)
    except HTTPException:
        raise
    except SQLAlchemyError:
        raise HTTPException(503, "PostgreSQL unavailable")
    return {
        "account_id": acct, "analysis_id": analysis_id, "dataset_id": ds,
        "count": len(rows),
        "totals": {"incoming_count": in_n, "incoming_volume": in_vol,
                   "outgoing_count": out_n, "outgoing_volume": out_vol},
        "transactions": [{
            "transaction_id": t.transaction_id, "source": t.source_account,
            "destination": t.destination_account, "amount": float(t.amount),
            "timestamp": _iso(t.timestamp), "transaction_type": t.transaction_type,
            "channel": t.channel,
            "direction": "outgoing" if t.source_account == acct else "incoming",
        } for t in rows],
    }
