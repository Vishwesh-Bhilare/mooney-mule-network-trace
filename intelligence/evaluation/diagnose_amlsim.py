"""DIAGNOSTIC ONLY (uses labels). What do AMLSim fraud rings actually look like?

Usage: python -m intelligence.evaluation.diagnose_amlsim --raw datasets/raw
Do not use these findings to tune thresholds and then report the same dataset's score as held-out.
"""
from __future__ import annotations

import argparse

import numpy as np
import pandas as pd
from sklearn.metrics import roc_auc_score

from intelligence.features.behaviour import account_features, passthrough_features


def main(raw: str):
    tx = pd.read_csv(f"{raw}/transactions.csv")
    al = pd.read_csv(f"{raw}/alerts.csv")
    al["fraud"] = al["IS_FRAUD"].astype(str).str.lower().isin(["true", "1"])
    fraud_ids = set(al.loc[al["fraud"], "ALERT_ID"])
    typ = al.drop_duplicates("ALERT_ID").set_index("ALERT_ID")["ALERT_TYPE"]
    ft = tx[tx["ALERT_ID"].isin(fraud_ids)].copy()
    ft["type"] = ft["ALERT_ID"].map(typ)
    normal = tx[tx["ALERT_ID"] == -1]
    print(f"transactions: {len(tx):,}; in fraud alerts: {len(ft):,}; normal: {len(normal):,}")

    print("\n== Amounts (fraud-alert vs normal), quantiles 5/25/50/75/95/99")
    q = [0.05, 0.25, 0.5, 0.75, 0.95, 0.99]
    print("fraud :", [round(float(ft.TX_AMOUNT.quantile(x)), 2) for x in q])
    print("normal:", [round(float(normal.TX_AMOUNT.quantile(x)), 2) for x in q])
    print("top 5 amounts overall:", tx.TX_AMOUNT.nlargest(5).round(0).tolist(), "| of which in fraud alerts:",
          int(tx.nlargest(5, "TX_AMOUNT")["ALERT_ID"].isin(fraud_ids).sum()))

    print("\n== Per-ring shape")
    g = ft.groupby("ALERT_ID").agg(type=("type", "first"), n_tx=("TX_ID", "size"), steps=("TIMESTAMP", lambda s: s.max() - s.min()),
                                   n_steps=("TIMESTAMP", "nunique"), amt_mean=("TX_AMOUNT", "mean"), amt_cv=("TX_AMOUNT", lambda s: s.std() / s.mean() if len(s) > 1 and s.mean() else 0),
                                   n_senders=("SENDER_ACCOUNT_ID", "nunique"), n_receivers=("RECEIVER_ACCOUNT_ID", "nunique"))
    print(g.groupby("type").agg(["median", "max"]).round(2).T.to_string())
    print("(steps = span in simulation steps; amt_cv = amount spread inside a ring, 0 = identical amounts)")

    # cycles: do amounts shrink/stay equal along the loop, and in what step order do hops occur?
    cyc = ft[ft.type == "cycle"].sort_values(["ALERT_ID", "TIMESTAMP", "TX_ID"])
    if len(cyc):
        same = (cyc.groupby("ALERT_ID")["TX_AMOUNT"].apply(lambda s: s.nunique() == 1)).mean()
        print(f"\ncycles whose hops all carry the same amount: {same:.0%}")
        print("cycle hop step spread (median distinct steps per cycle):", float(cyc.groupby("ALERT_ID")["TIMESTAMP"].nunique().median()))

    print("\n== Single-feature signal (ROC-AUC of each account feature for 'is in a fraud ring'; 0.5 = no signal)")
    t = tx.rename(columns={"SENDER_ACCOUNT_ID": "source_account", "RECEIVER_ACCOUNT_ID": "destination_account", "TX_AMOUNT": "amount"})
    t = t[(t.amount > 0) & (t.source_account != t.destination_account)].copy()
    t["t"] = t["TIMESTAMP"].astype(float) * 86400.0
    t["source_account"] = t["source_account"].astype(str)
    t["destination_account"] = t["destination_account"].astype(str)
    f = account_features(t).join(passthrough_features(t, window_s=48 * 3600)).fillna(0)
    members = set(ft.SENDER_ACCOUNT_ID.astype(str)) | set(ft.RECEIVER_ACCOUNT_ID.astype(str))
    y = f.index.isin(members).astype(int)
    rows = [(c, roc_auc_score(y, f[c])) for c in f.columns if f[c].nunique() > 1]
    for c, a in sorted(rows, key=lambda x: -abs(x[1] - 0.5))[:12]:
        print(f"  {c:12s} AUC {a:.3f}")
    print(f"\nbase rate of positives: {y.mean():.3f}")

    print("\n== Do fraud-ring accounts have ordinary traffic too? (median normal tx per account)")
    nn = normal.groupby("SENDER_ACCOUNT_ID").size()
    print("ring members:", float(nn.reindex([int(m) for m in members]).median()), "| all accounts:", float(nn.median()))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--raw", default="datasets/raw")
    main(ap.parse_args().raw)
