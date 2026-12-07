"""Investigation cases and evidence-based reports. PostgreSQL is the only source (restart-safe).

Reports contain stored facts only: scores, factors, chain/cycle transaction ids and the transfers
behind them. No LLM, no inference beyond what the pipeline persisted.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.models.tables import (
    AccountFeature, Analysis, AuditLog, Evidence, Investigation, NetworkAlert, NetworkMember, Transaction,
)

STATUSES = ("open", "in_review", "escalated", "closed")
TIMELINE_CAP = 500
CAVEATS = [
    "Scores rank accounts and networks for analyst review; they are not findings of wrongdoing.",
    "Chains and cycles are observed time-ordered transfer sequences, not attribution of specific funds (money is fungible).",
    "Graph patterns (hubs, cycles, pass-through) can also arise from legitimate activity such as marketplaces and payroll.",
    "TAMR weights and chain parameters are uncalibrated hypotheses.",
]


def _iso(d):
    return d.isoformat() if d else None


def _r(v, n=2):
    return None if v is None else round(float(v), n)


def _audit(db: Session, action: str, case_id: str, detail: dict | None = None) -> None:
    db.add(AuditLog(action=action, entity_type="investigation", entity_id=str(case_id), detail=detail))


def _case(db: Session, c: Investigation) -> dict:
    net = db.get(NetworkAlert, c.network_alert_id) if c.network_alert_id else None
    return {"id": c.id, "analysis_id": c.analysis_id, "network_id": net.network_id if net else None,
            "title": c.title, "status": c.status, "notes": c.notes, "created_by": c.created_by,
            "created_at": _iso(c.created_at), "updated_at": _iso(c.updated_at)}


def create_case(db: Session, analysis_id: str, network_id: str, title: str | None = None,
                notes: str | None = None, created_by: str | None = None) -> dict:
    if db.get(Analysis, analysis_id) is None:
        raise LookupError("unknown analysis_id (is it persisted in PostgreSQL?)")
    net = db.scalar(select(NetworkAlert).where(NetworkAlert.analysis_id == analysis_id,
                                               NetworkAlert.network_id == network_id))
    if net is None:
        raise LookupError("unknown network_id for this analysis")
    c = Investigation(analysis_id=analysis_id, network_alert_id=net.id, notes=notes, created_by=created_by,
                      title=title or f"Review {network_id} (risk {net.risk:.1f}, {net.size} accounts)")
    db.add(c)
    db.flush()
    _audit(db, "case.create", c.id, {"analysis_id": analysis_id, "network_id": network_id})
    db.commit()
    db.refresh(c)
    return _case(db, c)


def list_cases(db: Session, status: str | None = None, limit: int = 50) -> list[dict]:
    q = select(Investigation).order_by(Investigation.created_at.desc()).limit(limit)
    if status:
        q = q.where(Investigation.status == status)
    return [_case(db, c) for c in db.scalars(q).all()]


def get_case(db: Session, case_id: str) -> dict:
    c = db.get(Investigation, case_id)
    if c is None:
        raise LookupError("unknown case_id")
    return _case(db, c)


def update_case(db: Session, case_id: str, status: str | None = None, notes: str | None = None,
                title: str | None = None) -> dict:
    c = db.get(Investigation, case_id)
    if c is None:
        raise LookupError("unknown case_id")
    changes: dict = {}
    if status is not None:
        if status not in STATUSES:
            raise ValueError(f"status must be one of {STATUSES}")
        changes["status"] = {"from": c.status, "to": status}
        c.status = status
    if notes is not None:
        c.notes = notes
        changes["notes"] = "updated"
    if title is not None:
        c.title = title
        changes["title"] = "updated"
    if not changes:
        raise ValueError("nothing to update")
    _audit(db, "case.update", c.id, changes)
    db.commit()
    db.refresh(c)
    return _case(db, c)


def build_report(db: Session, case_id: str) -> dict:
    c = db.get(Investigation, case_id)
    if c is None:
        raise LookupError("unknown case_id")
    net = db.get(NetworkAlert, c.network_alert_id) if c.network_alert_id else None
    an = db.get(Analysis, c.analysis_id) if c.analysis_id else None
    if net is None or an is None:
        raise LookupError("case has no linked network/analysis (deleted?)")

    members = db.scalars(select(NetworkMember).where(NetworkMember.network_alert_id == net.id)).all()
    ids = [m.account_id for m in members]
    feats = {f.account_id: f for f in db.scalars(select(AccountFeature).where(
        AccountFeature.analysis_id == c.analysis_id, AccountFeature.account_id.in_(ids)))}
    ev = db.scalars(select(Evidence).where(Evidence.analysis_id == c.analysis_id,
                                           Evidence.account_id.in_(ids))).all()

    accounts = []
    for m in members:
        f = feats.get(m.account_id)
        accounts.append({
            "account_id": m.account_id, "risk": _r(f.risk if f else m.risk),
            "components": {k: {"score": _r(getattr(f, k.lower())), "weighted": _r(getattr(f, "c_" + k.lower()))}
                           for k in ("Sg", "Sb", "St", "Sf")} if f else {},
            "factors": list(f.factors or []) if f else [], "ev_depth": f.ev_depth if f else None,
            "in_temporal_cycle": f.in_temporal_cycle if f else None,
            "inflow": _r(f.in_sum) if f else None, "outflow": _r(f.out_sum) if f else None})
    accounts.sort(key=lambda a: -(a["risk"] or 0))

    ds = an.dataset_id
    internal = db.scalars(select(Transaction).where(
        Transaction.dataset_id == ds, Transaction.source_account.in_(ids),
        Transaction.destination_account.in_(ids))).all()
    agg: dict = {}
    for t in internal:
        e = agg.setdefault((t.source_account, t.destination_account), {
            "source": t.source_account, "target": t.destination_account, "count": 0, "amount": 0.0})
        e["count"] += 1
        e["amount"] += float(t.amount)
    edges = sorted(agg.values(), key=lambda e: -e["amount"])
    # Internal-transfer range for the summary sentence (the evidence timeline
    # alone can span a narrower window than the transfers themselves).
    stamps = [t.timestamp for t in internal if t.timestamp is not None]
    first_tx = _iso(min(stamps)) if stamps else None
    last_tx = _iso(max(stamps)) if stamps else None

    groups: dict = defaultdict(set)
    for e in ev:
        groups[(e.evidence_type, tuple(e.tx_ids or []))].add(e.account_id)

    def pack(kind):
        out = [{"accounts": sorted(a), "hops": len(tx), "transaction_ids": list(tx)}
               for (k, tx), a in groups.items() if k == kind]
        return sorted(out, key=lambda x: -x["hops"])

    ev_ids = {t for (_, tx) in groups for t in tx}
    ev_txs = db.scalars(select(Transaction).where(
        Transaction.dataset_id == ds, Transaction.transaction_id.in_(ev_ids))
        .order_by(Transaction.timestamp, Transaction.transaction_id).limit(TIMELINE_CAP)).all() if ev_ids else []
    timeline = [{"timestamp": _iso(t.timestamp), "transaction_id": t.transaction_id, "source": t.source_account,
                 "target": t.destination_account, "amount": float(t.amount)} for t in ev_txs]

    _audit(db, "case.report", c.id, {"accounts": len(ids), "timeline": len(timeline)})
    db.commit()
    return {
        "case": _case(db, c), "generated_at": datetime.now(timezone.utc).isoformat(), "dataset_id": ds,
        "network": {"network_id": net.network_id, "size": net.size, "risk": _r(net.risk), "mean_risk": _r(net.mean_risk),
                    "p90_risk": _r(net.p90_risk), "coordination": _r(net.coordination),
                    "internal_volume": _r(net.internal_volume),
                    "first_tx": first_tx, "last_tx": last_tx},
        "accounts": accounts, "internal_edges": edges,
        "evidence": {"chains": pack("chain"), "cycles": pack("cycle")},
        "timeline": timeline, "timeline_truncated": len(timeline) >= TIMELINE_CAP, "caveats": CAVEATS}


def _n(v, fmt=".1f"):
    return "n/a" if v is None else format(v, fmt)


def to_markdown(r: dict) -> str:
    c, n = r["case"], r["network"]
    L = [f"# Investigation report: {c['title']}", "",
         f"- Case `{c['id']}` · status **{c['status']}** · opened {c['created_at']} by {c['created_by'] or 'n/a'}",
         f"- Analysis `{c['analysis_id']}` · dataset `{r['dataset_id']}` · generated {r['generated_at']}", "",
         "## Network", "",
         f"**{n['network_id']}**: {n['size']} accounts · risk **{_n(n['risk'])}** (mean {_n(n['mean_risk'])}, "
         f"P90 {_n(n['p90_risk'])}) · coordination {_n(n['coordination'], '.0f')}% · "
         f"internal volume {_n(n['internal_volume'], ',.0f')}", "",
         "## Accounts (by risk)", "", "| Account | Risk | Sg | Sb | St | Sf | Why flagged |", "|---|---|---|---|---|---|---|"]
    for a in r["accounts"]:
        s = [_n(a["components"].get(k, {}).get("score")) for k in ("Sg", "Sb", "St", "Sf")]
        L.append(f"| {a['account_id']} | {_n(a['risk'])} | {' | '.join(s)} | {'; '.join(a['factors']) or 'no single dominant factor'} |")
    L += ["", "## Transfers inside the network", "", "| From | To | Transfers | Amount |", "|---|---|---|---|"]
    L += [f"| {e['source']} | {e['target']} | {e['count']} | {e['amount']:,.0f} |" for e in r["internal_edges"]]
    for title, key in (("Forwarding chains", "chains"), ("Cycles", "cycles")):
        L += ["", f"## {title} (observed transfer sequences)", ""]
        items = r["evidence"][key]
        L += [f"- {x['hops']} transfers · accounts {', '.join(x['accounts'])} · tx `{', '.join(x['transaction_ids'])}`"
              for x in items] or ["- none recorded"]
    L += ["", "## Evidence timeline", "", "| Time | Transaction | From | To | Amount |", "|---|---|---|---|---|"]
    L += [f"| {t['timestamp']} | {t['transaction_id']} | {t['source']} | {t['target']} | {t['amount']:,.0f} |" for t in r["timeline"]]
    if r["timeline_truncated"]:
        L.append("\n_Timeline truncated._")
    L += ["", "## Analyst notes", "", c["notes"] or "_none_", "", "## Caveats", ""] + [f"- {x}" for x in r["caveats"]]
    return "\n".join(L) + "\n"
