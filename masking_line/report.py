"""Build the analyst report from a pipeline result. Works on masked OR un-masked ids: it only
formats what it is given. No vault, no I/O."""
from __future__ import annotations

from datetime import datetime, timezone

import pandas as pd

CAVEAT = ("Analyst-support output. Scores rank accounts for review; they are not findings of wrongdoing. "
          "Observed transfer patterns are not fund attribution, and legitimate businesses can show "
          "similar structure.")


def _ts(v) -> str:
    return pd.Timestamp(v).strftime("%Y-%m-%d %H:%M:%S")


def _f(v, nd=2):
    return None if v is None or pd.isna(v) else round(float(v), nd)


def build_report(res: dict, tx: pd.DataFrame, job_id: str, top_networks: int = 10,
                 top_accounts: int = 25, members_per_network: int = 15, transfers_per_network: int = 50) -> dict:
    scores: pd.DataFrame = res["scores"]
    nets = res["networks"]
    net_of = {a: n["network_id"] for n in nets for a in n["members"]}

    def account(a: str) -> dict:
        r = scores.loc[a]
        return {"account_id": a, "risk": _f(r.R), "network_id": net_of.get(a),
                "components": {k: _f(r[k]) for k in ("Sg", "Sb", "St", "Sf")},
                "factors": res["explain"](a),
                "chain_evidence_tx_ids": list(res["ev_path"].get(a, []))[:20]}

    out_nets = []
    for n in nets[:top_networks]:
        m = set(n["members"])
        sub = tx[tx.source_account.isin(m) & tx.destination_account.isin(m)].sort_values(["timestamp", "transaction_id"])
        ranked = sorted(m, key=lambda a: -float(scores.R[a]))
        out_nets.append({
            "network_id": n["network_id"], "risk": _f(n["risk"]), "size": int(n["size"]),
            "mean_risk": _f(n["mean_risk"]), "p90_risk": _f(n["p90_risk"]),
            "coordination": _f(n["coordination"]), "internal_volume": _f(n["internal_volume"]),
            "members": [account(a) for a in ranked[:members_per_network]],
            "members_truncated": len(ranked) > members_per_network,
            "internal_transfers": [{"transaction_id": r.transaction_id, "source": r.source_account,
                                    "destination": r.destination_account, "amount": _f(r.amount),
                                    "timestamp": _ts(r.timestamp)} for r in sub.head(transfers_per_network).itertuples()],
            "transfers_truncated": len(sub) > transfers_per_network})
    top = scores["R"].sort_values(ascending=False).head(top_accounts).index
    return {
        "report_type": "trace.report", "version": 1, "job_id": job_id,
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "dataset": {"transactions": int(len(tx)), "accounts": int(len(scores)),
                    "first_timestamp": _ts(tx.timestamp.min()), "last_timestamp": _ts(tx.timestamp.max()),
                    "total_amount": _f(tx.amount.sum())},
        "summary": {"networks_flagged": len(nets),
                    "accounts_in_flagged_networks": len(net_of),
                    "highest_network_risk": _f(nets[0]["risk"]) if nets else None},
        "networks": out_nets,
        "top_accounts": [account(a) for a in top],
        "caveat": CAVEAT,
    }


def to_markdown(rep: dict) -> str:
    d, s = rep["dataset"], rep["summary"]
    L = [f"# TRACE report — job {rep['job_id']}", "",
         f"Generated {rep['generated_at']}. {rep['caveat']}", "",
         "## Dataset",
         f"- {d['transactions']:,} transactions, {d['accounts']:,} accounts",
         f"- Period: {d['first_timestamp']} to {d['last_timestamp']}",
         f"- Total value: {d['total_amount']:,.2f}", "",
         "## Summary",
         f"- Networks flagged: {s['networks_flagged']}",
         f"- Accounts in flagged networks: {s['accounts_in_flagged_networks']}",
         f"- Highest network risk: {s['highest_network_risk']}", ""]
    for n in rep["networks"]:
        L += [f"## {n['network_id']} — risk {n['risk']} ({n['size']} accounts)",
              f"Mean risk {n['mean_risk']}, P90 {n['p90_risk']}, coordination {n['coordination']}, "
              f"internal volume {n['internal_volume']:,.2f}", "",
              "| Account | Risk | Why flagged |", "|---|---|---|"]
        for a in n["members"]:
            L.append(f"| {a['account_id']} | {a['risk']} | {'; '.join(a['factors']) or '-'} |")
        if n["members_truncated"]:
            L.append(f"\n_Showing the {len(n['members'])} highest-risk of {n['size']} members._")
        L += ["", f"Internal transfers (first {len(n['internal_transfers'])}"
              f"{', truncated' if n['transfers_truncated'] else ''}):", "",
              "| Transaction | From | To | Amount | Time |", "|---|---|---|---|---|"]
        for t in n["internal_transfers"]:
            L.append(f"| {t['transaction_id']} | {t['source']} | {t['destination']} | {t['amount']:,.2f} | {t['timestamp']} |")
        L.append("")
    L += ["## Highest-risk accounts", "", "| Account | Risk | Network | Sg | Sb | St | Sf |", "|---|---|---|---|---|---|---|"]
    for a in rep["top_accounts"]:
        c = a["components"]
        L.append(f"| {a['account_id']} | {a['risk']} | {a['network_id'] or '-'} | {c['Sg']} | {c['Sb']} | {c['St']} | {c['Sf']} |")
    return "\n".join(L) + "\n"
