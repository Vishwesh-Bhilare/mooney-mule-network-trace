"""Multi-seed synthetic evaluation: are the headline numbers seed-specific?

Generates fresh synthetic datasets at several seeds the pipeline was not
tuned on (the committed results.json uses the generator's default seed 7),
runs the full pipeline + evaluation metrics for each, and reports the mean
and spread (std / min / max) across seeds.

Usage: python -m intelligence.evaluation.multi_seed [--seeds 11 42 101 2026]
Writes experiments/results_multiseed.json.
"""
from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

import numpy as np
import pandas as pd

from intelligence.evaluation.run import BUDGET, account_metrics, network_metrics
from intelligence.ingestion.generator import generate
from intelligence.ingestion.loader import normalise
from intelligence.pipeline import run

KEY_METRICS = [
    ("E4 TRACE hybrid (TAMR)", "pr_auc"), ("E4 TRACE hybrid (TAMR)", "precision@budget"),
    ("E4 TRACE hybrid (TAMR)", "f1@budget"),
    ("ablation: temporal pass-through only (St)", "pr_auc"),
    ("ablation: chain only (Sf)", "pr_auc"),
]
NET_METRICS = ["network_recall@50%coverage", "mean_best_jaccard", "mean_network_purity", "n_networks"]


def _summarise(values: list[float]) -> dict:
    v = np.asarray(values, dtype=float)
    return {"mean": round(float(v.mean()), 4), "std": round(float(v.std()), 4),
            "min": round(float(v.min()), 4), "max": round(float(v.max()), 4), "n": int(len(v))}


def main(seeds: list[int], out: str = "experiments/results_multiseed.json") -> dict:
    per_seed = {}
    for seed in seeds:
        t0 = time.time()
        tx_raw, _acc, gt = generate(seed=seed)
        tx, _rep = normalise(tx_raw)
        res = run(tx)
        df = res["scores"]
        y = pd.Series({a: 1 for a in gt}).reindex(df.index).fillna(0)
        rule = ((df.in_sum > 30000) & (df.out_sum > 0.8 * df.in_sum) & (df.out_sum < 1.05 * df.in_sum)
                & (df.in_cp >= 3)).astype(float)
        exps = {"E1 rule-based baseline": rule, "E2 behavioural ML (Isolation Forest, Sb)": df["Sb"],
                "E3 graph intelligence (Sg)": df["Sg"], "E4 TRACE hybrid (TAMR)": df["R"],
                "ablation: temporal pass-through only (St)": df["St"],
                "ablation: chain only (Sf)": df["Sf"]}
        per_seed[str(seed)] = {
            "n_accounts": int(len(df)), "n_planted_mules": int(y.sum()),
            "pipeline_seconds": round(time.time() - t0, 2),
            "account_level": {name: account_metrics(s.fillna(0), y, BUDGET) for name, s in exps.items()},
            "network_level": network_metrics(res["networks"], gt),
        }
        e4 = per_seed[str(seed)]["account_level"]["E4 TRACE hybrid (TAMR)"]
        nl = per_seed[str(seed)]["network_level"]
        print(f"seed {seed}: TAMR pr_auc={e4['pr_auc']:.3f} P@3%={e4['precision@budget']:.3f} "
              f"F1={e4['f1@budget']:.3f} | net recall={nl['network_recall@50%coverage']:.2f} "
              f"jaccard={nl['mean_best_jaccard']:.3f} purity={nl['mean_network_purity']:.3f} "
              f"n_networks={nl['n_networks']}", flush=True)

    summary = {"account_level": {}, "network_level": {}}
    for exp, metric in KEY_METRICS:
        summary["account_level"][f"{exp} :: {metric}"] = _summarise(
            [per_seed[str(s)]["account_level"][exp][metric] for s in seeds])
    for metric in NET_METRICS:
        summary["network_level"][metric] = _summarise(
            [float(per_seed[str(s)]["network_level"][metric]) for s in seeds])
    out_ = {"data": "SYNTHETIC (generated fresh per seed; not real bank data)",
            "seeds": seeds, "per_seed": per_seed, "summary_mean_std": summary}
    Path(out).parent.mkdir(exist_ok=True)
    Path(out).write_text(json.dumps(out_, indent=1))
    print("\n== across-seed summary (mean ± std [min..max])")
    for group in ("account_level", "network_level"):
        for k, v in summary[group].items():
            print(f"{k}: {v['mean']:.4f} ± {v['std']:.4f} [{v['min']:.4f}..{v['max']:.4f}] (n={v['n']})")
    return out_


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--seeds", type=int, nargs="+", default=[11, 42, 101, 2026])
    ap.add_argument("--out", default="experiments/results_multiseed.json")
    a = ap.parse_args()
    main(a.seeds, a.out)
