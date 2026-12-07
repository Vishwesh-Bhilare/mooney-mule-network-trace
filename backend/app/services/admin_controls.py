"""Admin account/transaction controls (TRACE-internal status flags).

A control is a recorded analyst/admin decision inside TRACE — held,
risk_reported or released — for one account in one analysis, optionally
tied to one specific transaction. TRACE never stops or freezes real bank
transfers; these rows only change what the UI shows and are audit-logged.
PostgreSQL is the only source (restart-safe), like investigation cases.
"""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.models.tables import (
    AccountControl, AccountFeature, Analysis, AuditLog, NetworkAlert, NetworkMember, Transaction,
)

STATUSES = ("held", "risk_reported", "complaint_filed", "released")


def _iso(d):
    return d.isoformat() if d else None


def _row(c: AccountControl) -> dict:
    return {"id": c.id, "analysis_id": c.analysis_id, "account_id": c.account_id,
            "transaction_id": c.transaction_id, "status": c.status, "reason": c.reason,
            "updated_by": c.updated_by, "created_at": _iso(c.created_at),
            "updated_at": _iso(c.updated_at)}


def _analysis(db: Session, analysis_id: str) -> Analysis:
    a = db.get(Analysis, analysis_id)
    if a is None:
        raise LookupError("unknown analysis_id (is it persisted in PostgreSQL?)")
    return a


def list_controls(db: Session, analysis_id: str) -> list[dict]:
    _analysis(db, analysis_id)
    rows = db.scalars(select(AccountControl)
                      .where(AccountControl.analysis_id == analysis_id)
                      .order_by(AccountControl.updated_at.desc())).all()
    return [_row(c) for c in rows]


def _upsert(db: Session, analysis_id: str, account_id: str, status: str,
            actor: str, transaction_id: str | None = None,
            reason: str | None = None) -> dict:
    a = _analysis(db, analysis_id)
    scored = db.scalar(select(AccountFeature.account_id).where(
        AccountFeature.analysis_id == analysis_id,
        AccountFeature.account_id == account_id))
    if scored is None:
        raise LookupError("unknown account for this analysis")
    if transaction_id is not None:
        tx = db.scalar(select(Transaction.transaction_id).where(
            Transaction.dataset_id == a.dataset_id,
            Transaction.transaction_id == transaction_id))
        if tx is None:
            raise LookupError("unknown transaction_id for this analysis dataset")

    c = db.scalar(select(AccountControl).where(
        AccountControl.analysis_id == analysis_id,
        AccountControl.account_id == account_id))
    if c is None:
        c = AccountControl(analysis_id=analysis_id, account_id=account_id, status=status)
        db.add(c)
        db.flush()
    c.status = status
    c.transaction_id = transaction_id
    if reason is not None:
        c.reason = reason
    c.updated_by = actor
    db.add(AuditLog(action=f"admin.{status}", entity_type="account_control",
                    entity_id=str(c.id),
                    detail={"analysis_id": analysis_id, "account_id": account_id,
                            "transaction_id": transaction_id, "reason": reason,
                            "actor": actor}))
    db.commit()
    db.refresh(c)
    return _row(c)


def hold_account(db, analysis_id, account_id, actor, reason=None) -> dict:
    return _upsert(db, analysis_id, account_id, "held", actor, None, reason)


def release_account(db, analysis_id, account_id, actor, reason=None) -> dict:
    return _upsert(db, analysis_id, account_id, "released", actor, None, reason)


def report_risk(db, analysis_id, account_id, actor, reason=None) -> dict:
    return _upsert(db, analysis_id, account_id, "risk_reported", actor, None, reason)


def network_members(db: Session, analysis_id: str, network_id: str) -> list[str]:
    """Member accounts of one flagged network in one analysis (404 if unknown)."""
    _analysis(db, analysis_id)
    net = db.scalar(select(NetworkAlert).where(NetworkAlert.analysis_id == analysis_id,
                                                NetworkAlert.network_id == network_id))
    if net is None:
        raise LookupError("unknown network_id for this analysis")
    return [m.account_id for m in db.scalars(select(NetworkMember)
            .where(NetworkMember.network_alert_id == net.id)).all()]


def set_network_status(db, analysis_id, network_id, actor, status, reason=None) -> dict:
    """Apply one admin status (e.g. held = stop in TRACE) to every member account
    of a flagged network. Used to stop a whole suspected mule network at once,
    or release it after cross-verification clears it."""
    members = network_members(db, analysis_id, network_id)
    if not members:
        raise LookupError("network has no member accounts")
    rows = [_upsert(db, analysis_id, acct, status, actor, None, reason) for acct in members]
    db.add(AuditLog(action=f"admin.network_{status}", entity_type="network",
                    entity_id=network_id,
                    detail={"analysis_id": analysis_id, "network_id": network_id,
                            "accounts": members, "status": status, "actor": actor,
                            "reason": reason}))
    db.commit()
    return {"network_id": network_id, "analysis_id": analysis_id, "status": status,
            "accounts_updated": len(rows), "controls": rows}


def hold_network(db, analysis_id, network_id, actor, reason=None) -> dict:
    return set_network_status(db, analysis_id, network_id, actor, "held", reason)


def release_network(db, analysis_id, network_id, actor, reason=None) -> dict:
    return set_network_status(db, analysis_id, network_id, actor, "released", reason)


def hold_transaction(db, analysis_id, transaction_id, actor, reason=None) -> dict:
    """Hold one specific transfer: the control sits on its source account,
    carrying the transaction_id so the UI can mark that exact transfer."""
    a = _analysis(db, analysis_id)
    tx = db.scalar(select(Transaction).where(
        Transaction.dataset_id == a.dataset_id,
        Transaction.transaction_id == transaction_id))
    if tx is None:
        raise LookupError("unknown transaction_id for this analysis dataset")
    return _upsert(db, analysis_id, tx.source_account, "held", actor,
                   transaction_id, reason)
