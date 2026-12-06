"""TAMR: Temporal Account-Mule Risk fusion, network grouping and explanations.

R(i) = 0.30*Sg + 0.25*Sb + 0.25*St + 0.20*Sf   (initial hypotheses, NOT validated weights)
R(C) = a*mean + b*P90 + g*coordination          (a,b,g = 0.4,0.4,0.2, uncalibrated)
Nothing here labels an account criminal; scores rank accounts for analyst review.
"""
from __future__ import annotations

import networkx as nx
import numpy as np
import pandas as pd

W = {"Sg": 0.30, "Sb": 0.25, "St": 0.25, "Sf": 0.20}
NET_W = (0.4, 0.4, 0.2)


def fuse(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    for k in W:
        df[k] = df[k].fillna(0.0).clip(0, 100)
        df[f"c_{k}"] = W[k] * df[k]
    df["R"] = df[[f"c_{k}" for k in W]].sum(axis=1)
    return df


def explain(row, ev_depth, ev_cycle) -> list[str]:
    out = []
    a = row.name
    if a in ev_cycle:
        out.append(f"Part of a time-respecting transfer cycle ({len(ev_cycle[a])} transfers)")
    if ev_depth.get(a, 0) >= 3:
        out.append(f"On a forwarding chain of {ev_depth[a]} hops (observed paths, not fund attribution)")
    if row.get("fwd_frac", 0) and row["fwd_frac"] >= 0.5 and row.get("fwd_n", 0) >= 3:
        out.append(f"Re-sent {row['fwd_frac']:.0%} of incoming volume within 12h ({int(row['fwd_n'])} incoming transfers)")
    if row["Sb"] >= 90:
        out.append(f"Behavioural profile in the top {100 - row['Sb']:.0f}% most unusual (Isolation Forest)")
    if row["Sg"] >= 90 and a not in ev_cycle:
        out.append("High structural centrality (may also be legitimate hub behaviour)")
    return out


def group_networks(G: nx.DiGraph, scores: pd.Series, evidence_edges, high_q=0.97, low_q=0.92, min_size=3):
    """Evidence-linked grouping. Accounts are linked ONLY by transfers that sit on observed
    forwarding chains/cycles (not by mere adjacency), and only accounts whose own risk is above the
    lower threshold are kept. A component needs at least one seed above the upper threshold."""
    hi, lo = scores.quantile(high_q), scores.quantile(low_q)
    H = nx.Graph()
    for u, v in evidence_edges:
        if scores.get(u, 0) >= lo and scores.get(v, 0) >= lo:
            H.add_edge(u, v)
    return [set(c) for c in nx.connected_components(H) if len(c) >= min_size and any(scores[a] >= hi for a in c)]


def network_risk(G: nx.DiGraph, members: set[str], scores: pd.Series) -> dict:
    r = scores[list(members)]
    internal = sum(d["amount"] for u, v, d in G.subgraph(members).edges(data=True))
    out_all = sum(d["amount"] for u in members for _, _, d in G.out_edges(u, data=True))
    coord = 100.0 * internal / out_all if out_all else 0.0
    a, b, g = NET_W
    return {"members": sorted(members), "size": len(members), "mean_risk": float(r.mean()), "p90_risk": float(np.percentile(r, 90)),
            "coordination": coord, "risk": float(a * r.mean() + b * np.percentile(r, 90) + g * coord),
            "internal_volume": float(internal)}
