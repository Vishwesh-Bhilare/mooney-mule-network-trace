"""Bounded, timestamp-aware path search between two accounts.

Returns OBSERVED transfer sequences where each hop starts at or after the previous hop and within
`max_gap_s`. This is not attribution of specific funds (money is fungible).
"""
from __future__ import annotations

import pandas as pd


def find_paths(tx: pd.DataFrame, source: str, target: str, max_hops: int = 5, max_gap_s: float = 24 * 3600,
               max_paths: int = 20) -> list[dict]:
    out_by = {a: g.sort_values("t") for a, g in tx.groupby("source_account")}
    results: list[dict] = []

    def dfs(node, last_t, path, seen):
        if len(results) >= max_paths or len(path) >= max_hops:
            return
        g = out_by.get(node)
        if g is None:
            return
        cand = g[(g["t"] >= last_t) & (g["t"] <= last_t + max_gap_s)] if path else g
        for r in cand.head(40).itertuples(index=False):
            if r.destination_account in seen:
                continue
            step = path + [r]
            if r.destination_account == target:
                results.append(_fmt(step))
            else:
                dfs(r.destination_account, r.t, step, seen | {r.destination_account})

    dfs(source, 0.0, [], {source})
    return sorted(results, key=lambda p: (p["hops"], p["total_hours"]))


def _fmt(step):
    return {"hops": len(step), "total_hours": round((step[-1].t - step[0].t) / 3600, 2),
            "transfers": [{"transaction_id": r.transaction_id, "from": r.source_account, "to": r.destination_account,
                           "amount": float(r.amount), "timestamp": str(r.timestamp),
                           "gap_hours_from_previous": round((r.t - step[i - 1].t) / 3600, 2) if i else None}
                          for i, r in enumerate(step)]}
