"""Admin queue + cyber-crime complaint workflow for flagged networks.

The model (TAMR pipeline) has already grouped likely mule networks into
NetworkAlerts. An admin employee does not browse the full transaction graph:
the admin queue lists only those flagged networks. From there the admin can
hold/stop a network (TRACE-internal controls), generate a complaint report
with the self-attention encoder (intelligence/attention_report.py), cross-
verify it against the evidence, and only then file it to Cyber Crime.

Filing marks the network's accounts ``complaint_filed`` inside TRACE and
produces the downloadable complaint pack (markdown). TRACE never freezes a
real bank account or contacts a real portal — the bank / cyber cell acts on
the filed complaint.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.app.models.tables import (
    AccountControl, AccountFeature, Analysis, AuditLog, CyberComplaint, Evidence,
    NetworkAlert, NetworkMember, Transaction,
)
from backend.app.services import admin_controls as controls_svc
from intelligence.attention_report import REQUIRED_CHECKLIST_KEYS, build_attention_report

STATUSES = ("draft", "verified", "rejected", "filed")
TIMELINE_CAP = 500


def _iso(d):
    return d.isoformat() if d else None


def _r(v, n=2):
    return None if v is None else round(float(v), n)


def _audit(db: Session, action: str, complaint_id: str, detail: dict | None = None) -> None:
    db.add(AuditLog(action=action, entity_type="cyber_complaint",
                    entity_id=str(complaint_id), detail=detail))


def _analysis(db: Session, analysis_id: str) -> Analysis:
    a = db.get(Analysis, analysis_id)
    if a is None:
        raise LookupError("unknown analysis_id (is it persisted in PostgreSQL?)")
    return a


def _network(db: Session, analysis_id: str, network_id: str) -> NetworkAlert:
    _analysis(db, analysis_id)
    net = db.scalar(select(NetworkAlert).where(NetworkAlert.analysis_id == analysis_id,
                                                NetworkAlert.network_id == network_id))
    if net is None:
        raise LookupError("unknown network_id for this analysis")
    return net


def _complaint_row(c: CyberComplaint) -> dict:
    return {"id": c.id, "analysis_id": c.analysis_id, "network_id": c.network_id,
            "network_alert_id": c.network_alert_id,
            "primary_subject_account_id": c.primary_subject_account_id,
            "status": c.status, "report": c.report or {}, "report_markdown": c.report_markdown,
            "checklist": c.checklist or {}, "verification_notes": c.verification_notes,
            "verified_by": c.verified_by, "verified_at": _iso(c.verified_at),
            "complaint_ref": c.complaint_ref, "external_reference": c.external_reference,
            "filing_notes": c.filing_notes, "filed_by": c.filed_by, "filed_at": _iso(c.filed_at),
            "created_by": c.created_by, "created_at": _iso(c.created_at), "updated_at": _iso(c.updated_at)}


def _latest_complaint(db: Session, analysis_id: str, network_id: str) -> CyberComplaint | None:
    return db.scalar(select(CyberComplaint)
                     .where(CyberComplaint.analysis_id == analysis_id,
                            CyberComplaint.network_id == network_id)
                     .order_by(CyberComplaint.created_at.desc()))


# ---------------------------------------------------------------- admin queue

def list_admin_queue(db: Session, analysis_id: str, min_risk: float = 50.0) -> list[dict]:
    """Flagged networks only (the model's NetworkAlerts at/above ``min_risk``),
    each with its member accounts, control summary and latest complaint."""
    an = _analysis(db, analysis_id)
    nets = db.scalars(select(NetworkAlert)
                      .where(NetworkAlert.analysis_id == analysis_id, NetworkAlert.risk >= min_risk)
                      .order_by(NetworkAlert.risk.desc())).all()
    control_status = {c.account_id: c.status for c in db.scalars(select(AccountControl)
                        .where(AccountControl.analysis_id == analysis_id)).all()}
    out = []
    for net in nets:
        members = db.scalars(select(NetworkMember)
                             .where(NetworkMember.network_alert_id == net.id)).all()
        ids = [m.account_id for m in members]
        internal_count = 0
        if ids:
            internal_count = db.scalar(
                select(func.count()).select_from(Transaction).where(
                    Transaction.dataset_id == an.dataset_id,
                    Transaction.source_account.in_(ids),
                    Transaction.destination_account.in_(ids))) or 0
        summary = {"held": 0, "risk_reported": 0, "complaint_filed": 0, "released": 0, "none": 0}
        for acct in ids:
            summary[control_status.get(acct, "none")] = summary.get(control_status.get(acct, "none"), 0) + 1
        latest = _latest_complaint(db, analysis_id, net.network_id)
        top = max(members, key=lambda m: (m.risk or 0), default=None)
        out.append({
            "network_id": net.network_id, "size": net.size, "risk": _r(net.risk),
            "mean_risk": _r(net.mean_risk), "p90_risk": _r(net.p90_risk),
            "coordination": _r(net.coordination), "internal_volume": _r(net.internal_volume),
            "internal_transfers": int(internal_count),
            "accounts": [{"account_id": m.account_id, "risk": _r(m.risk),
                          "control_status": control_status.get(m.account_id)}
                         for m in sorted(members, key=lambda m: -(m.risk or 0))],
            "primary_subject_account_id": top.account_id if top else None,
            "controls_summary": summary,
            "latest_complaint": ({"id": latest.id, "status": latest.status,
                                  "complaint_ref": latest.complaint_ref,
                                  "primary_subject_account_id": latest.primary_subject_account_id,
                                  "created_at": _iso(latest.created_at)} if latest else None),
        })
    return out


# ------------------------------------------------------- complaint generation

def _network_payload(db: Session, analysis_id: str, network_id: str):
    """Stored facts for one flagged network: features, edges, evidence, timeline."""
    net = _network(db, analysis_id, network_id)
    an = db.get(Analysis, analysis_id)
    members = db.scalars(select(NetworkMember)
                         .where(NetworkMember.network_alert_id == net.id)).all()
    ids = [m.account_id for m in members]
    feats = {f.account_id: f for f in db.scalars(select(AccountFeature).where(
        AccountFeature.analysis_id == analysis_id, AccountFeature.account_id.in_(ids)))}
    accounts = [{
        "account_id": m.account_id, "risk": _r(feats[m.account_id].risk if m.account_id in feats else m.risk),
        "components": ({k: _r(getattr(f, k.lower())) for k in ("Sg", "Sb", "St", "Sf")}
                       if (f := feats.get(m.account_id)) else {}),
        "factors": list(f.factors or []) if (f := feats.get(m.account_id)) else [],
        "ev_depth": f.ev_depth if (f := feats.get(m.account_id)) else None,
        "in_temporal_cycle": f.in_temporal_cycle if (f := feats.get(m.account_id)) else None,
        "in_sum": _r(f.in_sum) if (f := feats.get(m.account_id)) else None,
        "out_sum": _r(f.out_sum) if (f := feats.get(m.account_id)) else None,
    } for m in members]
    accounts.sort(key=lambda a: -(a["risk"] or 0))

    ds = an.dataset_id
    internal = db.scalars(select(Transaction).where(
        Transaction.dataset_id == ds, Transaction.source_account.in_(ids),
        Transaction.destination_account.in_(ids))).all()
    agg: dict = {}
    for t in internal:
        e = agg.setdefault((t.source_account, t.destination_account),
                           {"source": t.source_account, "target": t.destination_account,
                            "count": 0, "amount": 0.0, "transaction_ids": []})
        e["count"] += 1
        e["amount"] += float(t.amount)
        e["transaction_ids"].append(t.transaction_id)
    edges = sorted(agg.values(), key=lambda e: -e["amount"])

    ev = db.scalars(select(Evidence).where(Evidence.analysis_id == analysis_id,
                                           Evidence.account_id.in_(ids))).all()
    groups: dict = defaultdict(set)
    for e in ev:
        groups[(e.evidence_type, tuple(e.tx_ids or []))].add(e.account_id)

    def pack(kind):
        items = [{"accounts": sorted(a), "hops": len(tx), "transaction_ids": list(tx)}
                 for (k, tx), a in groups.items() if k == kind]
        return sorted(items, key=lambda x: -x["hops"])

    ev_ids = {t for (_, tx) in groups for t in tx}
    ev_txs = db.scalars(select(Transaction).where(
        Transaction.dataset_id == ds, Transaction.transaction_id.in_(ev_ids))
        .order_by(Transaction.timestamp, Transaction.transaction_id).limit(TIMELINE_CAP)).all() if ev_ids else []
    timeline = [{"timestamp": _iso(t.timestamp), "transaction_id": t.transaction_id,
                 "source": t.source_account, "target": t.destination_account,
                 "amount": float(t.amount)} for t in ev_txs]
    network = {"network_id": net.network_id, "size": net.size, "risk": net.risk,
               "mean_risk": net.mean_risk, "p90_risk": net.p90_risk,
               "coordination": net.coordination, "internal_volume": net.internal_volume}
    return net, network, accounts, edges, {"chains": pack("chain"), "cycles": pack("cycle")}, timeline, ds


def complaint_to_markdown(c: CyberComplaint, r: dict) -> str:
    p = r.get("prediction") or {}
    accounts = r.get("accounts") or []
    L = [f"# Cyber-crime complaint ({c.status}): suspected mule network {c.network_id}", "",
         f"- Complaint `{c.id}` · status **{c.status}**" + (f" · reference **{c.complaint_ref}**" if c.complaint_ref else ""),
         f"- Analysis `{c.analysis_id}` · network `{c.network_id}` · primary subject account `{c.primary_subject_account_id or 'n/a'}`",
         f"- Generated by {c.created_by or 'n/a'} at {c.created_at} · verification: {c.verification_notes or 'pending'}"
         + (f" by {c.verified_by} at {c.verified_at}" if c.verified_by else ""), "",
         "## Model prediction", "",
         (r.get("summary") or ""),
         f"\nNetwork risk **{p.get('risk')}** ({p.get('band')}) · mean {p.get('mean_risk')}, P90 {p.get('p90_risk')} · "
         f"coordination {p.get('coordination')}% · internal volume {p.get('internal_volume')}", "",
         "## Self-attention analysis", "",
         f"{(r.get('model') or {}).get('method', '')}", "",
         "| Account | Risk | Attention influence | Attention received | Why flagged |",
         "|---|---|---|---|---|"]
    for a in accounts:
        L.append(f"| {a.get('account_id')} | {a.get('risk')} | {a.get('attention_influence')} | "
                 f"{a.get('attention_received')} | {'; '.join(a.get('factors') or []) or 'no single dominant factor'} |")
    L += ["", "## Strongest attention-linked account pairs", "", "| From | To | Attention | Observed transfers |", "|---|---|---|---|"]
    for pair in r.get("top_attention_pairs") or []:
        ot = pair.get("observed_transfer")
        observed = f"{ot['count']} transfers, {ot['amount']:,.0f}" if ot else "none observed"
        L.append(f"| {pair.get('from_account')} | {pair.get('to_account')} | {pair.get('attention')} | {observed} |")
    ev = r.get("evidence") or {}
    for title, key in (("Forwarding chains", "chains"), ("Cycles", "cycles")):
        L += ["", f"## {title} (observed transfer sequences)", ""]
        L += [f"- {x['hops']} transfers · accounts {', '.join(x['accounts'])} · tx `{', '.join(x['transaction_ids'])}`"
              for x in ev.get(key) or []] or ["- none recorded"]
    L += ["", "## Evidence timeline", "", "| Time | Transaction | From | To | Amount |", "|---|---|---|---|---|"]
    L += [f"| {t.get('timestamp')} | {t.get('transaction_id')} | {t.get('source')} | {t.get('target')} | {t.get('amount')} |"
          for t in (r.get("timeline") or [])]
    L += ["", "## Recommended actions", ""] + [f"- {x}" for x in r.get("recommended_actions") or []]
    L += ["", "## Admin cross-verification", "",
          f"- Checklist: {c.checklist or {}}",
          f"- Notes: {c.verification_notes or 'pending'}",
          f"- Filing notes: {c.filing_notes or 'n/a'}", "",
          "## Caveats", ""] + [f"- {x}" for x in r.get("caveats") or []]
    return "\n".join(L) + "\n"


def generate_complaint(db: Session, analysis_id: str, network_id: str, actor: str) -> dict:
    net, network, accounts, edges, evidence, timeline, ds = _network_payload(db, analysis_id, network_id)
    report = build_attention_report(network, accounts, edges, evidence, timeline,
                                    analysis_id=analysis_id, dataset_id=ds)
    c = CyberComplaint(analysis_id=analysis_id, network_alert_id=net.id, network_id=network_id,
                       primary_subject_account_id=report["primary_subject_account_id"],
                       status="draft", report=report, checklist={}, created_by=actor)
    db.add(c)
    db.flush()
    report = {**report, "complaint_id": c.id}
    c.report = report
    c.report_markdown = complaint_to_markdown(c, report)
    _audit(db, "complaint.generate", c.id,
           {"analysis_id": analysis_id, "network_id": network_id,
            "primary_subject_account_id": c.primary_subject_account_id, "actor": actor})
    db.commit()
    db.refresh(c)
    return _complaint_row(c)


def get_complaint(db: Session, complaint_id: str) -> dict:
    c = db.get(CyberComplaint, complaint_id)
    if c is None:
        raise LookupError("unknown complaint_id")
    return _complaint_row(c)


def latest_complaint(db: Session, analysis_id: str, network_id: str) -> dict:
    _network(db, analysis_id, network_id)
    c = _latest_complaint(db, analysis_id, network_id)
    if c is None:
        raise LookupError("no complaint generated for this network yet")
    return _complaint_row(c)


def list_complaints(db: Session, analysis_id: str | None = None, status: str | None = None) -> list[dict]:
    q = select(CyberComplaint).order_by(CyberComplaint.created_at.desc()).limit(100)
    if analysis_id:
        q = q.where(CyberComplaint.analysis_id == analysis_id)
    if status:
        if status not in STATUSES:
            raise ValueError(f"status must be one of {STATUSES}")
        q = q.where(CyberComplaint.status == status)
    return [_complaint_row(c) for c in db.scalars(q).all()]


def _complaint(db: Session, complaint_id: str) -> CyberComplaint:
    c = db.get(CyberComplaint, complaint_id)
    if c is None:
        raise LookupError("unknown complaint_id")
    return c


def verify_complaint(db: Session, complaint_id: str, actor: str, decision: str,
                     notes: str | None = None, checklist: dict | None = None) -> dict:
    """Admin cross-verification gate: a draft can become verified only when every
    required checklist item is ticked; otherwise it can be rejected with notes."""
    c = _complaint(db, complaint_id)
    if decision not in ("verified", "rejected"):
        raise ValueError('decision must be "verified" or "rejected"')
    if c.status != "draft":
        raise ValueError(f"only a draft complaint can be verified (current status: {c.status})")
    checklist = checklist or {}
    if decision == "verified":
        missing = [k for k in REQUIRED_CHECKLIST_KEYS if not checklist.get(k)]
        if missing:
            raise ValueError(f"verification checklist incomplete: {', '.join(missing)}")
    c.checklist = {k: bool(v) for k, v in checklist.items()}
    c.verification_notes = notes
    c.status = decision
    if decision == "verified":
        c.verified_by = actor
        c.verified_at = datetime.now(timezone.utc)
    _audit(db, f"complaint.{decision}", c.id,
           {"actor": actor, "notes": notes, "checklist": c.checklist})
    # keep the downloadable pack in step with the workflow state
    c.report_markdown = complaint_to_markdown(c, c.report or {})
    db.commit()
    db.refresh(c)
    return _complaint_row(c)


def file_complaint(db: Session, complaint_id: str, actor: str,
                   external_reference: str | None = None, notes: str | None = None) -> dict:
    """File a verified complaint: assign its reference and mark every account in
    the network ``complaint_filed`` (action on the holder/scammer is then for
    the bank / cyber cell on this filed complaint)."""
    c = _complaint(db, complaint_id)
    if c.status != "verified":
        raise ValueError(f"only a verified complaint can be filed (current status: {c.status})")
    ref = (external_reference or "").strip() or f"CC-{datetime.now(timezone.utc):%Y}-{c.id[:8].upper()}"
    c.status = "filed"
    c.complaint_ref = ref
    c.external_reference = ref
    c.filing_notes = notes
    c.filed_by = actor
    c.filed_at = datetime.now(timezone.utc)
    _audit(db, "complaint.file", c.id,
           {"actor": actor, "complaint_ref": ref, "network_id": c.network_id,
            "primary_subject_account_id": c.primary_subject_account_id})
    c.report_markdown = complaint_to_markdown(c, c.report or {})
    db.commit()

    members = controls_svc.network_members(db, c.analysis_id, c.network_id)
    for acct in members:
        controls_svc._upsert(db, c.analysis_id, acct, "complaint_filed", actor, None,
                             f"Cyber-crime complaint {ref} filed for network {c.network_id}")
    db.refresh(c)
    return _complaint_row(c)
