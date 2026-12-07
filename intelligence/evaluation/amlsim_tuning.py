"""Why does AMLSim fail, and do tighter chain-linking rules fix it?

Hypothesis (from the backlog): the original AMLSim run used a 48h chain
window (2 simulation steps at the assumed 24h/step) and min_amount=0 on
day-resolution timestamps, so unrelated transfers link into chains and
merge every fraud ring into one giant network (results_amlsim.json:
n_networks=1, mean_best_jaccard 0.002).

Method: count chain links (predecessor-linked hops, deep-chain hops, cycle
edges) and run the full pipeline under several linking rules. Rings are
split alternately (stratified by pattern) into a TUNE half and a TEST half;
the rule is selected on TUNE rings only and reported on TEST rings.

Usage: python -m intelligence.evaluation.amlsim_tuning
Writes experiments/results_amlsim_tuning.json.
"""
from __future__ import annotations

import json
import time
from collections import defaultdict
from pathlib import Path

import pandas as pd

from intelligence.evaluation.run import network_metrics
from intelligence.ingestion.loader import normalise
from intelligence.pipeline import run
from intelligence.temporal.chains import find_chains

PT_WINDOW_S = 48 * 3600  # unchanged from the original AMLSim run; only chain linking varies

# (label, chain_kw) — base is the original run's linking rule.
GRID = [
    ("base w48h min0 r0.4", {"window_s": 48 * 3600, "min_amount": 0.0, "min_ratio": 0.4}),
    ("w0h min0 r0.4 (same-step only)", {"window_s": 0.0, "min_amount": 0.0, "min_ratio": 0.4}),
    ("w24h min0 r0.4", {"window_s": 24 * 3600, "min_amount": 0.0, "min_ratio": 0.4}),
    ("w24h min150 r0.4 (~median)", {"window_s": 24 * 3600, "min_amount": 150.0, "min_ratio": 0.4}),
    ("w24h min440 r0.4 (~p75)", {"window_s": 24 * 3600, "min_amount": 440.0, "min_ratio": 0.4}),
    ("w48h min440 r0.4", {"window_s": 48 * 3600, "min_amount": 440.0, "min_ratio": 0.4}),
    ("w24h min440 r0.8", {"window_s": 24 * 3600, "min_amount": 440.0, "min_ratio": 0.8}),
    ("w24h min150 r0.8", {"window_s": 24 * 3600, "min_amount": 150.0, "min_ratio": 0.8}),
    ("w24h min440 r0.4 maxpred10", {"window_s": 24 * 3600, "min_amount": 440.0, "min_ratio": 0.4, "max_pred": 10}),
    ("w72h min440 r0.8", {"window_s": 72 * 3600, "min_amount": 440.0, "min_ratio": 0.8}),
    # Amount-equality rules (added after diagnose_amlsim: AMLSim cycle hops all
    # carry the SAME amount, fraud amounts are ~3-20 vs normal median ~157, so
    # absolute min_amount thresholds exclude every fraud hop; ratio ~1 links
    # equal-amount hops instead).
    ("w48h min0 r0.9", {"window_s": 48 * 3600, "min_amount": 0.0, "min_ratio": 0.9}),
    ("w72h min0 r0.9", {"window_s": 72 * 3600, "min_amount": 0.0, "min_ratio": 0.9}),
    ("w72h min0 r0.9 maxpred5", {"window_s": 72 * 3600, "min_amount": 0.0, "min_ratio": 0.9, "max_pred": 5}),
    ("w96h min0 r0.9", {"window_s": 96 * 3600, "min_amount": 0.0, "min_ratio": 0.9}),
    ("w72h min0 r0.95", {"window_s": 72 * 3600, "min_amount": 0.0, "min_ratio": 0.95}),
]


def split_rings(gt: dict):
    """Alternate rings within each pattern: balanced tune/test halves."""
    by_pattern: dict[str, list[str]] = defaultdict(list)
    seen = {}
    for g in gt.values():
        for rid in g.get("ring_ids", [g["ring_id"]]):
            seen[rid] = g.get("pattern", rid.rsplit("-", 1)[-1])
    for rid, pat in seen.items():
        by_pattern[pat].append(rid)
    tune, test = set(), set()
    for pat, rids in by_pattern.items():
        for i, rid in enumerate(sorted(rids)):
            (tune if i % 2 == 0 else test).add(rid)
    return tune, test


def subset_gt(gt: dict, ring_ids: set) -> dict:
    out = {}
    for acct, g in gt.items():
        mine = [r for r in g.get("ring_ids", [g["ring_id"]]) if r in ring_ids]
        if mine:
            out[acct] = {**g, "ring_ids": mine, "ring_id": mine[0]}
    return out


def _net_summary(networks, gt_sub) -> dict:
    m = network_metrics(networks, gt_sub)
    by_pattern: dict[str, list[float]] = defaultdict(list)
    for rid, d in m["per_ring"].items():
        by_pattern[rid.rsplit("-", 1)[-1]].append(1.0 if d["coverage"] >= 0.5 else 0.0)
    return {"network_recall@50%coverage": m["network_recall@50%coverage"],
            "mean_best_jaccard": round(m["mean_best_jaccard"], 4),
            "n_networks": m["n_networks"],
            "mean_network_purity": round(m["mean_network_purity"], 4),
            "max_network_size": max((n["size"] for n in networks), default=0),
            "recall@50%_by_pattern": {k: round(sum(v) / len(v), 4) for k, v in sorted(by_pattern.items())}}


def main(data_dir: str = "datasets/processed/amlsim_v1",
         out: str = "experiments/results_amlsim_tuning.json") -> dict:
    d = Path(data_dir)
    tx, _rep = normalise(pd.read_csv(d / "transactions.csv"))
    gt = json.loads((d / "ground_truth.json").read_text())
    tune_ids, test_ids = split_rings(gt)
    gt_tune, gt_test = subset_gt(gt, tune_ids), subset_gt(gt, test_ids)
    print(f"transactions={len(tx):,} rings tune={len(tune_ids)} test={len(test_ids)}", flush=True)

    rows = []
    for label, kw in GRID:
        t0 = time.time()
        depth, pred, cycle_edges = find_chains(tx, **kw)
        links = {"linked_hops": int((pred >= 0).sum()), "deep_hops_depth>=3": int((depth >= 3).sum()),
                 "cycle_edges": len(cycle_edges)}
        res = run(tx, chain_kw=kw, pt_window_s=PT_WINDOW_S)
        nets = res["networks"]
        row = {"label": label, "chain_kw": kw, "chain_links": links,
               "seconds": round(time.time() - t0, 1),
               "tune": _net_summary(nets, gt_tune), "test": _net_summary(nets, gt_test)}
        rows.append(row)
        print(f"{label:34s} links={links['linked_hops']:>9,} deep={links['deep_hops_depth>=3']:>9,} "
              f"cyc={links['cycle_edges']:>6,} | tune recall={row['tune']['network_recall@50%coverage']:.3f} "
              f"jac={row['tune']['mean_best_jaccard']:.4f} n={row['tune']['n_networks']} "
              f"maxsize={row['tune']['max_network_size']} | test recall={row['test']['network_recall@50%coverage']:.3f} "
              f"jac={row['test']['mean_best_jaccard']:.4f}", flush=True)

    def key(r):
        return (r["tune"]["network_recall@50%coverage"], r["tune"]["mean_best_jaccard"])
    best = max(rows, key=key)
    base = rows[0]
    result = {"data_dir": data_dir, "pt_window_s": PT_WINDOW_S,
              "split": {"tune_rings": len(tune_ids), "test_rings": len(test_ids),
                        "method": "alternate ring ids within each pattern (stratified)"},
              "grid": rows,
              "selected_on_tune": best["label"], "selected_chain_kw": best["chain_kw"],
              "selected_on_test": best["test"], "base_on_test": base["test"],
              "note": ("Rule selected on TUNE rings only (max recall@50%coverage, then mean best "
                       "Jaccard); TEST figures for that rule are the held-out report. Base rule is "
                       "the original 48h/min_amount=0 run.")}
    Path(out).parent.mkdir(exist_ok=True)
    Path(out).write_text(json.dumps(result, indent=1))
    print(f"\nselected on tune: {best['label']}")
    print(f"  test {best['test']}")
    print(f"base on test: {base['test']}")
    return result


if __name__ == "__main__":
    main()
