"""Four experiments against planted ground truth (SYNTHETIC data). Labels are used ONLY here."""
from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.metrics import average_precision_score

from intelligence.ingestion.loader import normalise
from intelligence.pipeline import run

BUDGET = 0.03  # alert budget: top 3% of accounts (fixed in advance, not derived from labels)


def account_metrics(score: pd.Series, y: pd.Series, budget: float = BUDGET) -> dict:
    y = y.reindex(score.index).fillna(0).astype(int)
    k = max(1, int(round(budget * len(score))))
    flagged = score.sort_values(ascending=False, kind="stable").index[:k]
    tp = int(y[flagged].sum())
    fp = k - tp
    fn = int(y.sum()) - tp
    tn = len(y) - int(y.sum()) - fp
    p, r = tp / k, tp / max(1, y.sum())
    return {"pr_auc": float(average_precision_score(y, score)), "precision@budget": p, "recall@budget": r,
            "f1@budget": 2 * p * r / (p + r) if p + r else 0.0, "fpr@budget": fp / max(1, fp + tn), "flagged": k, "tp": tp, "fp": fp}


def network_metrics(networks, gt: dict) -> dict:
    rings: dict[str, set] = {}
    for a, m in gt.items():
        for rid in m.get("ring_ids", [m["ring_id"]]):  # an account may belong to several rings
            rings.setdefault(rid, set()).add(a)
    detail, hits = {}, 0
    for rid, members in rings.items():
        best = max(((len(members & set(n["members"])) / len(members | set(n["members"])), len(members & set(n["members"])) / len(members), n["network_id"])
                    for n in networks), default=(0, 0, None))
        detail[rid] = {"best_jaccard": round(best[0], 3), "coverage": round(best[1], 3), "network": best[2]}
        hits += best[1] >= 0.5
    pure = [sum(a in gt for a in n["members"]) / n["size"] for n in networks]
    return {"network_recall@50%coverage": hits / len(rings), "mean_best_jaccard": float(np.mean([d["best_jaccard"] for d in detail.values()])),
            "n_networks": len(networks), "mean_network_purity": float(np.mean(pure)) if pure else 0.0, "per_ring": detail}


def main(data_dir: str = "datasets/processed/synthetic_v1", out: str = "experiments/results.json", chain_kw: dict | None = None,
         pt_window_s: float = 12 * 3600, budget: float = BUDGET):
    d = Path(data_dir)
    tx, rep = normalise(pd.read_csv(d / "transactions.csv"))
    gt = json.loads((d / "ground_truth.json").read_text())
    t0 = time.time()
    res = run(tx, chain_kw=chain_kw, pt_window_s=pt_window_s)
    latency = time.time() - t0
    df = res["scores"]
    y = pd.Series({a: 1 for a in gt}).reindex(df.index).fillna(0)
    # Experiment 1: rule-based baseline (classic AML-style rule: high-value, near-equal in/out, many sources)
    rule = ((df.in_sum > 30000) & (df.out_sum > 0.8 * df.in_sum) & (df.out_sum < 1.05 * df.in_sum) & (df.in_cp >= 3)).astype(float)
    exps = {"E1 rule-based baseline": rule, "E2 behavioural ML (Isolation Forest, Sb)": df["Sb"],
            "E3 graph intelligence (Sg)": df["Sg"], "E4 TRACE hybrid (TAMR)": df["R"],
            "ablation: temporal pass-through only (St)": df["St"], "ablation: chain only (Sf)": df["Sf"]}
    out_ = {"data": "SYNTHETIC (generated; not real bank data)", "validation": rep, "n_accounts": int(len(df)), "n_planted_mules": int(y.sum()),
            "alert_budget": budget, "chain_params": chain_kw or "defaults", "pt_window_s": pt_window_s, "pipeline_seconds": round(latency, 2), "account_level": {}}
    for name, s in exps.items():
        out_["account_level"][name] = account_metrics(s.fillna(0), y, budget)
    out_["network_level"] = network_metrics(res["networks"], gt)
    Path(out).parent.mkdir(exist_ok=True)
    Path(out).write_text(json.dumps(out_, indent=1))
    return out_


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default="datasets/processed/synthetic_v1")
    ap.add_argument("--out", default="experiments/results.json")
    ap.add_argument("--chain-window-h", type=float, default=6)
    ap.add_argument("--min-ratio", type=float, default=0.4)
    ap.add_argument("--min-amount", type=float, default=2000)
    ap.add_argument("--pt-window-h", type=float, default=12)
    ap.add_argument("--budget", type=float, default=BUDGET)
    a = ap.parse_args()
    r = main(a.data, a.out, {"window_s": a.chain_window_h * 3600, "min_ratio": a.min_ratio, "min_amount": a.min_amount},
             a.pt_window_h * 3600, a.budget)
    print(json.dumps({k: v for k, v in r.items() if k not in ("network_level",)}, indent=1))
    nl = r["network_level"]
    print({k: v for k, v in nl.items() if k != "per_ring"})
    for k, v in nl["per_ring"].items():
        print(k, v)
