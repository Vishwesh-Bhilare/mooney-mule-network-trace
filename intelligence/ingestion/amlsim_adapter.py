"""Convert IBM AMLSim output (accounts.csv, alerts.csv, transactions.csv) to TRACE format.

Usage (from project root):
    python -m intelligence.ingestion.amlsim_adapter --raw datasets/raw --out datasets/processed/amlsim_v1 [--step-hours 24]

AMLSim timestamps are integer simulation STEPS, not clock times. We map step k to
START + k * step_hours. The default of 24h (one step = one day) is an ASSUMPTION: check the
AMLSim conf.json used to generate the data. Hour-level forwarding logic cannot be evaluated on
day-resolution data; use chain windows measured in steps (see the printed summary).

Ground truth: every ALERT_ID flagged IS_FRAUD in alerts.csv is one "ring". Ring members are all
accounts that send or receive a transaction carrying that ALERT_ID. Non-fraud alerts (similar-looking
legitimate patterns) are NOT positives; they act as hard negatives. Labels are written to a separate
file and never read by the detection pipeline.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import pandas as pd

START = pd.Timestamp("2026-01-01")


def _bool(s: pd.Series) -> pd.Series:
    return s.astype(str).str.strip().str.lower().isin(["true", "1", "t", "yes"])


def convert(raw: str, out: str, step_hours: float = 24.0, prefix: str = "A") -> dict:
    raw_d, out_d = Path(raw), Path(out)
    out_d.mkdir(parents=True, exist_ok=True)
    tx = pd.read_csv(raw_d / "transactions.csv")
    alerts = pd.read_csv(raw_d / "alerts.csv")
    accts = pd.read_csv(raw_d / "accounts.csv")

    canon = pd.DataFrame({
        "transaction_id": "TX" + tx["TX_ID"].astype(str),
        "source_account": prefix + tx["SENDER_ACCOUNT_ID"].astype(str),
        "destination_account": prefix + tx["RECEIVER_ACCOUNT_ID"].astype(str),
        "amount": tx["TX_AMOUNT"].astype(float),
        "timestamp": START + pd.to_timedelta(tx["TIMESTAMP"].astype(float) * step_hours, unit="h"),
        "transaction_type": tx["TX_TYPE"].astype(str),
        "channel": "AMLSIM",
    })
    canon.to_csv(out_d / "transactions.csv", index=False)

    # ---- ground truth rings from fraud alerts
    alerts["fraud"] = _bool(alerts["IS_FRAUD"])
    fraud_ids = set(alerts.loc[alerts["fraud"], "ALERT_ID"])
    alert_type = alerts.drop_duplicates("ALERT_ID").set_index("ALERT_ID")["ALERT_TYPE"].to_dict()
    in_alert = tx[tx["ALERT_ID"].isin(fraud_ids)]
    gt: dict[str, dict] = {}
    for r in in_alert.itertuples(index=False):
        rid = f"ALERT{r.ALERT_ID}-{alert_type.get(r.ALERT_ID, 'unknown')}"
        for acc in (prefix + str(r.SENDER_ACCOUNT_ID), prefix + str(r.RECEIVER_ACCOUNT_ID)):
            g = gt.setdefault(acc, {"ring_ids": [], "pattern": alert_type.get(r.ALERT_ID, "unknown")})
            if rid not in g["ring_ids"]:
                g["ring_ids"].append(rid)
    for g in gt.values():
        g["ring_id"] = g["ring_ids"][0]
    (out_d / "ground_truth.json").write_text(json.dumps(gt))

    acc_out = pd.DataFrame({"account_id": prefix + accts["ACCOUNT_ID"].astype(str), "account_type": accts["ACCOUNT_TYPE"].astype(str)})
    acc_out.to_csv(out_d / "accounts.csv", index=False)

    steps = tx["TIMESTAMP"]
    rings = {rid for g in gt.values() for rid in g["ring_ids"]}
    summary = {
        "transactions": int(len(tx)), "accounts": int(len(accts)),
        "timestamp_steps": {"min": float(steps.min()), "max": float(steps.max()), "unique": int(steps.nunique())},
        "assumed_step_hours": step_hours,
        "amount_quantiles": {str(q): round(float(tx["TX_AMOUNT"].quantile(q)), 2) for q in (0.05, 0.25, 0.5, 0.75, 0.95, 0.99)},
        "fraud_alert_groups": len(fraud_ids), "non_fraud_alert_groups": int(alerts.loc[~alerts["fraud"], "ALERT_ID"].nunique()),
        "ring_types": alerts[alerts["fraud"]].drop_duplicates("ALERT_ID")["ALERT_TYPE"].value_counts().to_dict(),
        "ground_truth_accounts": len(gt), "ground_truth_rings": len(rings),
        "accounts_in_multiple_rings": int(sum(len(g["ring_ids"]) > 1 for g in gt.values())),
        "fraud_flagged_accounts_in_accounts_csv": int(_bool(accts["IS_FRAUD"]).sum()),
        "tx_per_step_median": float(tx.groupby("TIMESTAMP").size().median()),
    }
    (out_d / "summary.json").write_text(json.dumps(summary, indent=1))
    return summary


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--raw", default="datasets/raw")
    ap.add_argument("--out", default="datasets/processed/amlsim_v1")
    ap.add_argument("--step-hours", type=float, default=24.0)
    a = ap.parse_args()
    print(json.dumps(convert(a.raw, a.out, a.step_hours), indent=1))
