"""Proper fund-flow simulation for TRACE.

A holder has X rupees and wants them at a destination account. How the money
gets there changes what graph intelligence sees:

  direct         SRC -> DEST                                  (single hop)
  layered        SRC -> MID -> MID -> ... -> DEST             (pass-through chain)
  fan_in         SRC-01..SRC-n -> COLLECTOR -> DEST           (funds gathered together)
  scatter_gather SRC -> MID-01..MID-n -> DEST                 (split, then recombine)

The generated transfers are scored with the SAME detectors the live pipeline
uses — temporal forwarding chains (6h window, >=2,000 floor, 0.4x-1.02x amount
consistency, see temporal/chains.py) and 12h pass-through (features/behaviour.py)
— combined into an explainable path score. Because the detectors are real, the
knobs interact the way they do on live data: hop delays beyond 6h break chain
linkage, splits below the 2,000 floor are not chained, and pass-through (St)
only reaches full weight after 3+ forwarded transfers, exactly as in TAMR.

This is a simulation of OBSERVED patterns, not attribution of specific funds
(money is fungible) and not evidence of wrongdoing: payroll and marketplaces
can gather/split legitimately.
"""
from __future__ import annotations

import math
from datetime import timedelta

import networkx as nx
import numpy as np
import pandas as pd

from intelligence.features.behaviour import passthrough_features
from intelligence.temporal.chains import chain_evidence, find_chains

MODES = {
    "direct": {
        "label": "Direct transfer",
        "blurb": "Origin sends the full amount straight to the destination. No path, no intermediary.",
    },
    "layered": {
        "label": "Layered via intermediaries",
        "blurb": "Instead of sending together, funds pass through different bank accounts one after another, then reach the destination.",
    },
    "fan_in": {
        "label": "Gather into one account",
        "blurb": "Funds held in different bank accounts are brought together into a single collector account, which then forwards them on.",
    },
    "scatter_gather": {
        "label": "Split & recombine",
        "blurb": "The amount is split across several accounts first, then recombined at the destination.",
    },
    "tree": {
        "label": "Branching tree",
        "blurb": "No straight line: funds branch out like a tree — splitting at every account, spreading through many intermediaries, then recombining at the destination. Real mule networks spread this way.",
    },
}

# Path-score weights (initial hypotheses for the simulator, same spirit as TAMR's).
WEIGHTS = {"chain": 0.28, "passthrough": 0.22, "dwell": 0.20, "structure": 0.18, "symmetry": 0.08, "amount": 0.04}
CHAIN_WINDOW_S = 6 * 3600
PT_WINDOW_S = 12 * 3600
CHAIN_MIN_AMOUNT = 2000.0

BASE_TS = pd.Timestamp("2026-01-05 09:00:00")


def _clamp(v, lo, hi):
    return max(lo, min(hi, v))


def _split_equal(total: float, n: int) -> list[float]:
    """Equal parts summing exactly to total (equal splits are themselves a signal)."""
    part = round(total / n, 2) if n else 0.0
    parts = [part] * (n - 1) if n > 1 else []
    if n > 1:
        parts.append(round(total - part * (n - 1), 2))
    elif n == 1:
        parts = [round(total, 2)]
    return parts


def _effective_tree(branches: int, depth: int) -> tuple[int, int]:
    """Clamp a branching tree so the leaf count stays drawable (<= 9 leaves)."""
    branches = int(_clamp(branches, 2, 6))
    depth = int(_clamp(depth, 1, 3))
    while branches ** depth > 9 and depth > 1:
        depth -= 1
    return branches, depth


def _tree_levels(branches: int, depth: int) -> list[list[str]]:
    """Account-Doubling ids per level: depth 2, branches 2 -> [[MID-01, MID-02], [MID-03..MID-06]]."""
    levels, n = [], 0
    for _ in range(depth):
        count = branches if not levels else len(levels[-1]) * branches
        levels.append([f"MID-{n + i + 1:02d}" for i in range(count)])
        n += count
    return levels


def _nodes_for(mode: str, total: float, intermediaries: int, source_count: int, split_count: int, tree_depth: int = 2):
    """Nodes with layout hints (col = flow level left->right, row = position within level)."""
    def node(aid, label, role, bal, col, row):
        return {"id": aid, "label": label, "role": role, "initial_balance": round(bal, 2), "col": col, "row": row}

    if mode == "fan_in":
        nodes = [node(f"SRC-{i+1:02d}", "Source account", "source", total / source_count, 0, i) for i in range(source_count)]
        nodes.append(node("MID-01", "Collector account", "collector", 0.0, 1, 0))
        nodes.append(node("DEST", "Destination", "destination", 0.0, 2, 0))
    elif mode == "scatter_gather":
        nodes = [node("SRC-01", "Origin account", "origin", total, 0, 0)]
        nodes += [node(f"MID-{i+1:02d}", "Intermediary", "intermediary", 0.0, 1, i) for i in range(split_count)]
        nodes.append(node("DEST", "Destination", "destination", 0.0, 2, 0))
    elif mode == "tree":
        branches, depth = _effective_tree(split_count, tree_depth)
        nodes = [node("SRC-01", "Origin account", "origin", total, 0, 0)]
        for lvl, ids in enumerate(_tree_levels(branches, depth), start=1):
            nodes += [node(a, f"Intermediary (level {lvl})", "intermediary", 0.0, lvl, i) for i, a in enumerate(ids)]
        nodes.append(node("DEST", "Destination", "destination", 0.0, depth + 1, 0))
    elif mode == "layered":
        nodes = [node("SRC-01", "Origin account", "origin", total, 0, 0)]
        nodes += [node(f"MID-{i+1:02d}", "Intermediary", "intermediary", 0.0, i + 1, 0) for i in range(intermediaries)]
        nodes.append(node("DEST", "Destination", "destination", 0.0, intermediaries + 1, 0))
    else:  # direct
        nodes = [node("SRC-01", "Origin account", "origin", total, 0, 0),
                 node("DEST", "Destination", "destination", 0.0, 1, 0)]
    return nodes


def _one_pass(mode: str, total: float, intermediaries: int, source_count: int, split_count: int,
              retention: float, delay_h: float, t0: pd.Timestamp, tree_depth: int = 2) -> list[dict]:
    """Transfers for one run of the pattern starting at t0. retention is a fraction kept by each intermediary."""
    rows = []

    def add(src, dst, amount, ts):
        rows.append({"source_account": src, "destination_account": dst,
                     "amount": round(float(amount), 2), "timestamp": ts})

    if mode == "direct":
        add("SRC-01", "DEST", total, t0)
    elif mode == "layered":
        chain = ["SRC-01"] + [f"MID-{i+1:02d}" for i in range(intermediaries)] + ["DEST"]
        amount = total
        for hop in range(len(chain) - 1):
            add(chain[hop], chain[hop + 1], amount, t0 + pd.Timedelta(hours=hop * delay_h))
            if chain[hop + 1] != "DEST":  # intermediary keeps its cut before forwarding
                amount = round(amount * (1 - retention), 2)
    elif mode == "fan_in":
        chunks = _split_equal(total, source_count)
        for i, chunk in enumerate(chunks):
            add(f"SRC-{i+1:02d}", "MID-01", chunk, t0 + pd.Timedelta(hours=0.25 * i))
        fwd_at = t0 + pd.Timedelta(hours=0.25 * (source_count - 1) + delay_h)
        add("MID-01", "DEST", round(total * (1 - retention), 2), fwd_at)
    elif mode == "scatter_gather":
        chunks = _split_equal(total, split_count)
        for i, chunk in enumerate(chunks):
            add("SRC-01", f"MID-{i+1:02d}", chunk, t0 + pd.Timedelta(hours=0.25 * i))
        for i, chunk in enumerate(chunks):
            add(f"MID-{i+1:02d}", "DEST", round(chunk * (1 - retention), 2),
                t0 + pd.Timedelta(hours=delay_h + 0.25 * i))
    elif mode == "tree":
        branches, depth = _effective_tree(split_count, tree_depth)
        levels = _tree_levels(branches, depth)
        # Amount arriving at each node in the current level; origin holds all of X.
        current: dict[str, float] = {"SRC-01": total}
        parents = ["SRC-01"]
        for lvl, ids in enumerate(levels):
            nxt: dict[str, float] = {}
            for p_i, parent in enumerate(parents):
                # Origin forwards everything; intermediaries keep their cut first.
                fwd = current[parent] if parent == "SRC-01" else round(current[parent] * (1 - retention), 2)
                children = ids[p_i * branches:(p_i + 1) * branches]
                for c_i, (child, chunk) in enumerate(zip(children, _split_equal(fwd, branches))):
                    add(parent, child, chunk, t0 + pd.Timedelta(hours=lvl * delay_h + 0.1 * (p_i * branches + c_i)))
                    nxt[child] = chunk
            current, parents = nxt, ids
        for i, leaf in enumerate(parents):
            add(leaf, "DEST", round(current[leaf] * (1 - retention), 2),
                t0 + pd.Timedelta(hours=depth * delay_h + 0.1 * i))
    return rows


def build_transactions(mode: str, total_amount: float, intermediaries: int = 3, source_count: int = 4,
                       split_count: int = 4, retention_pct: float = 2.0, delay_hours: float = 1.0,
                       repeats: int = 1, tree_depth: int = 2) -> pd.DataFrame:
    """Canonical-schema DataFrame (sorted by time, with epoch column `t` like ingestion.loader)."""
    retention = _clamp(retention_pct, 0.0, 30.0) / 100.0
    delay_h = _clamp(delay_hours, 0.05, 72.0)
    repeats = int(_clamp(repeats, 1, 5))
    if mode == "layered":
        one_span_h = (intermediaries + 1) * delay_h
    elif mode == "fan_in":
        one_span_h = 0.25 * (source_count - 1) + delay_h
    elif mode == "scatter_gather":
        one_span_h = delay_h + 0.25 * (split_count - 1)
    elif mode == "tree":
        _b, _d = _effective_tree(split_count, tree_depth)
        one_span_h = _d * delay_h + 0.1 * (_b ** _d)
    else:
        one_span_h = 0.0
    # Keep repeats' chains from bleeding into each other (6h chain window + margin).
    repeat_gap = pd.Timedelta(hours=max(24.0, one_span_h + 8.0))

    rows: list[dict] = []
    for r in range(repeats):
        rows += _one_pass(mode, total_amount, intermediaries, source_count, split_count,
                          retention, delay_h, BASE_TS + r * repeat_gap, tree_depth=tree_depth)
    df = pd.DataFrame(rows)
    df = df.sort_values(["timestamp", "source_account", "destination_account"]).reset_index(drop=True)
    df["transaction_id"] = [f"SIM-{i+1:04d}" for i in range(len(df))]
    df["transaction_type"] = "TRANSFER"
    df["channel"] = "SIMULATION"
    df["t"] = (df["timestamp"] - pd.Timestamp("1970-01-01")) / pd.Timedelta(seconds=1)
    return df


def _amount_score(amount: float) -> float:
    if amount <= 1000:
        return 0.0
    return _clamp(100.0 * (math.log10(amount) - 3.0) / (math.log10(5_000_000) - 3.0), 0, 100)


def _fan_score(degree: int) -> float:
    """Gather/scatter strength from fan-in or fan-out degree (2->55, 3->80, 4->91, 6->98)."""
    if degree < 2:
        return 0.0
    return 100.0 * (1 - 0.45 ** (degree - 1))


def _longest_static_path(G: nx.DiGraph) -> int:
    """Longest path (in edges) in the simulated DAG; simulations are acyclic by construction."""
    if not G.edges:
        return 0
    best = 0
    dist = {n: 0 for n in G}
    try:
        order = list(nx.topological_sort(G))
    except nx.NetworkXUnfeasible:
        return 0
    for u in order:
        for v in G.successors(u):
            dist[v] = max(dist[v], dist[u] + 1)
            best = max(best, dist[v])
    return best


def score_simulation(tx: pd.DataFrame, nodes_meta: list[dict], params: dict) -> dict:
    depth, pred, cyc_edges = find_chains(tx, window_s=CHAIN_WINDOW_S, min_amount=CHAIN_MIN_AMOUNT)
    ev_depth, ev_path, ev_cycle = chain_evidence(tx, depth, pred, cyc_edges)
    # chain_evidence only keeps >=3-hop evidence (the live Sf rule); for a single
    # simulated pass we also credit the raw linked depth (a 2-hop gather/scatter
    # path is still a linked chain), so track the deepest edge per account here.
    raw_depth = {}
    for i, (s, d) in enumerate(zip(tx["source_account"], tx["destination_account"])):
        raw_depth[s] = max(raw_depth.get(s, 0), int(depth[i]))
        raw_depth[d] = max(raw_depth.get(d, 0), int(depth[i]))
    pt = passthrough_features(tx, window_s=PT_WINDOW_S)

    G = nx.DiGraph()
    for r in tx.itertuples(index=False):
        if G.has_edge(r.source_account, r.destination_account):
            G[r.source_account][r.destination_account]["amount"] += float(r.amount)
            G[r.source_account][r.destination_account]["count"] += 1
        else:
            G.add_edge(r.source_account, r.destination_account, amount=float(r.amount), count=1)
    btw = nx.betweenness_centrality(G) if len(G) > 2 else {n: 0.0 for n in G}

    stats = {}
    for node in nodes_meta:
        a = node["id"]
        ins = tx[tx.destination_account == a]
        outs = tx[tx.source_account == a]
        pin = ins["amount"].sum() if len(ins) else 0.0
        pout = outs["amount"].sum() if len(outs) else 0.0
        fwd_frac = float(pt.loc[a, "fwd_frac"]) if a in pt.index and pd.notna(pt.loc[a, "fwd_frac"]) else 0.0
        fwd_n = int(pt.loc[a, "fwd_n"]) if a in pt.index and pd.notna(pt.loc[a, "fwd_n"]) else 0
        dwell = float(pt.loc[a, "dwell_med_h"]) if a in pt.index and pd.notna(pt.loc[a, "dwell_med_h"]) else None
        stats[a] = {
            **node,
            "inflow": round(float(pin), 2), "outflow": round(float(pout), 2),
            "in_n": int(len(ins)), "out_n": int(len(outs)),
            "indeg": G.in_degree(a) if a in G else 0, "outdeg": G.out_degree(a) if a in G else 0,
            "retained": round(float(pin - pout), 2) if pin and pout else 0.0,
            "fwd_frac": round(fwd_frac, 4), "fwd_n": fwd_n, "dwell_med_h": dwell,
            "chain_depth": int(raw_depth.get(a, 0)),
            "betweenness": round(float(btw.get(a, 0.0)), 4),
            "final_balance": round(float(node["initial_balance"] + pin - pout), 2),
        }

    intermediaries = [s for s in stats.values() if s["inflow"] > 0 and s["outflow"] > 0]
    longest_chain = int(depth.max()) if len(depth) else 0
    chain_score = 0.0 if longest_chain <= 1 else min(100.0, 25.0 * (longest_chain - 1))

    def st_of(s) -> float:  # identical rule to TAMR's St in pipeline.py
        return 100.0 * s["fwd_frac"] * (min(s["fwd_n"], 3) / 3.0)

    passthrough_score = max((st_of(s) for s in intermediaries), default=0.0)
    dwells = [s["dwell_med_h"] for s in intermediaries if s["dwell_med_h"] is not None]
    dwell_speeds = [100.0 * math.exp(-d / 6.0) for d in dwells]
    dwell_score = float(np.median(dwell_speeds)) if dwell_speeds else 0.0

    def symmetry_of(s) -> float:
        top = max(s["inflow"], s["outflow"])
        return 100.0 * (1 - abs(s["inflow"] - s["outflow"]) / top) if top else 0.0

    symmetry_score = max((symmetry_of(s) for s in intermediaries), default=0.0)
    breadth_score = 100.0 * (1 - 0.55 ** len(intermediaries)) if intermediaries else 0.0
    gather_score = max((_fan_score(s["indeg"]) for s in intermediaries), default=0.0)
    scatter_score = max((_fan_score(s["outdeg"]) for s in stats.values() if s["role"] in ("origin", "source")), default=0.0)
    structure_score = max(breadth_score, gather_score, scatter_score)
    amount_score = _amount_score(params["total_amount"])

    raw = {"chain": chain_score, "passthrough": passthrough_score, "dwell": dwell_score,
           "structure": structure_score, "symmetry": symmetry_score, "amount": amount_score}
    score = _clamp(sum(WEIGHTS[k] * raw[k] for k in WEIGHTS), 0, 100)
    band = "High priority" if score >= 70 else "Needs review" if score >= 50 else "Low"
    verdict = ("Strong money-mule pattern — this path would be flagged high priority for review."
               if band == "High priority" else
               "Mule-like features — this path would be flagged for review before it completes."
               if band == "Needs review" else
               "No meaningful mule pattern — graph intelligence sees an ordinary transfer path.")

    # Per-account score: the path score, weighted by the account's role in it.
    # Intermediaries inherit it (tempered by how much they keep back); the
    # originator and destination are scored lower — they start/end the pattern
    # rather than passing funds through.
    for s in stats.values():
        if s in intermediaries:
            s["score"] = round(_clamp(score * (0.85 + 0.15 * symmetry_of(s) / 100.0), 0, 100), 1)
        elif s["role"] in ("origin", "source"):
            s["score"] = round(score * 0.55, 1)
        else:
            s["score"] = round(score * 0.35, 1)

    factors = _factors(params, stats, intermediaries, longest_chain, dwells, symmetry_score, tx)
    delivered = round(float(tx.loc[tx.destination_account == "DEST", "amount"].sum()), 2)
    metrics = {
        "transfers": int(len(tx)),
        "accounts": int(len(stats)),
        "longest_chain_hops": longest_chain,
        "longest_static_path_hops": _longest_static_path(G),
        "total_volume": round(float(tx["amount"].sum()), 2),
        "delivered_to_destination": delivered,
        "retained_by_intermediaries": round(sum(s["retained"] for s in intermediaries), 2),
        "median_dwell_hours": round(float(np.median(dwells)), 2) if dwells else None,
        "intermediaries": len(intermediaries),
        "max_indeg": max((s["indeg"] for s in stats.values()), default=0),
        "max_outdeg": max((s["outdeg"] for s in stats.values()), default=0),
    }
    return {
        "prediction": {
            "score": round(score, 1), "band": band, "verdict": verdict,
            "components": {k: {"score": round(float(raw[k]), 1), "weight": WEIGHTS[k],
                               "weighted": round(WEIGHTS[k] * raw[k], 1)} for k in WEIGHTS},
            "factors": factors,
        },
        "accounts": [stats[n["id"]] for n in nodes_meta],
        "metrics": metrics,
    }


def _factors(params: dict, stats: dict, intermediaries: list, longest_chain: int,
             dwells: list, symmetry_score: float, tx: pd.DataFrame) -> list[str]:
    out = []
    mode, delay = params["mode"], params["delay_hours"]
    if mode == "direct":
        out.append("Single hop, origin to destination: no intermediary, no pass-through and no chain for graph intelligence to link. "
                   "The amount alone does not create a mule pattern.")
        return out
    if longest_chain >= 3:
        out.append("Funds move through a chain of accounts in quick succession before reaching the destination — "
                   "a classic layering pattern.")
    elif longest_chain == 2 and mode != "tree":
        out.append("Funds pass through a single intermediary account before reaching the destination.")
    elif delay > 6:
        out.append(f"Each hop is spaced about {delay:g} hours apart, so the movement looks like separate, unrelated "
                   "transfers. The route is unchanged — slower movement is simply harder to spot.")
    if intermediaries:
        worst = max(intermediaries, key=lambda s: s["fwd_frac"])
        out.append(f"{len(intermediaries)} account(s) both receive money and pass it on. "
                   f"The busiest passes on {worst['fwd_frac']:.0%} of what it receives, within hours.")
    if mode == "fan_in":
        collector = next((s for s in intermediaries if s["role"] == "collector"), None)
        if collector:
            out.append(f"Funds from {collector['indeg']} different accounts are gathered into one account and "
                       "forwarded together — a collection pattern.")
    if mode == "scatter_gather":
        out.append(f"The amount is split into equal parts across {params['split_count']} accounts, then recombined "
                   "at the destination — equal-sized splitting is itself a red flag.")
    if mode == "tree":
        out.append("Funds branch out like a tree — each account splits money to several more accounts, spreading "
                   "through many intermediaries before recombining at the destination. Real mule networks "
                   "spread this way, not in a single straight line.")
    if intermediaries and symmetry_score >= 95:
        out.append("Intermediary accounts keep almost nothing — they pass on at least 95% of what arrives, "
                   "with no visible reason to hold the money.")
    elif intermediaries and params["retention_pct"] >= 10:
        out.append(f"Intermediaries keep about {params['retention_pct']:g}% at each hop, but the destination "
                   "still receives the rest through the same accounts.")
    if params.get("repeats", 1) >= 3:
        out.append(f"The same pattern repeats {params['repeats']} times — repeated behaviour is much stronger "
                   "evidence than a one-off pass.")
    return out


def run_simulation(params: dict) -> dict:
    """Build the simulated transfers for `params`, score them, return a JSON-ready dict."""
    mode = params["mode"]
    total = round(float(params["total_amount"]), 2)
    clean = {
        "mode": mode,
        "total_amount": total,
        "intermediaries": int(_clamp(params.get("intermediaries", 3), 0, 6)),
        "source_count": int(_clamp(params.get("source_count", 4), 2, 6)),
        "split_count": int(_clamp(params.get("split_count", 4), 2, 6)),
        "retention_pct": float(_clamp(params.get("retention_pct", 2.0), 0.0, 30.0)),
        "delay_hours": float(_clamp(params.get("delay_hours", 1.0), 0.05, 72.0)),
        "repeats": int(_clamp(params.get("repeats", 1), 1, 5)),
        "tree_depth": int(_clamp(params.get("tree_depth", 2), 1, 3)),
    }
    if mode == "layered" and clean["intermediaries"] < 1:
        clean["intermediaries"] = 1
    if mode == "tree":  # keep the tree drawable: <= 9 leaf accounts
        clean["split_count"], clean["tree_depth"] = _effective_tree(clean["split_count"], clean["tree_depth"])
    nodes_meta = _nodes_for(mode, total, clean["intermediaries"], clean["source_count"], clean["split_count"],
                            tree_depth=clean["tree_depth"])
    tx = build_transactions(mode, total, clean["intermediaries"], clean["source_count"], clean["split_count"],
                            clean["retention_pct"], clean["delay_hours"], clean["repeats"],
                            tree_depth=clean["tree_depth"])
    scored = score_simulation(tx, nodes_meta, clean)

    edges = {}
    for r in tx.itertuples(index=False):
        key = (r.source_account, r.destination_account)
        e = edges.setdefault(key, {"source": key[0], "target": key[1], "amount": 0.0, "count": 0})
        e["amount"] = round(e["amount"] + float(r.amount), 2)
        e["count"] += 1
    scored.update({
        "params": clean,
        "mode_label": MODES[mode]["label"],
        "transactions": [{"transaction_id": r.transaction_id, "source": r.source_account,
                          "destination": r.destination_account, "amount": float(r.amount),
                          "timestamp": r.timestamp.strftime("%Y-%m-%dT%H:%M:%S") + "Z"} for r in tx.itertuples(index=False)],
        "edges": sorted(edges.values(), key=lambda e: (e["source"], e["target"])),
        "caveat": "Simulation only. Scores describe the observed transfer pattern, not proof of wrongdoing — "
                  "payroll, marketplaces and treasury sweeps can gather, split and forward legitimately.",
    })
    return scored
