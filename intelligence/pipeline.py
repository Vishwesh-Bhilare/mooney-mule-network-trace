"""End-to-end TRACE pipeline: normalised transactions -> graph -> signals -> TAMR -> networks."""
from __future__ import annotations

import pandas as pd

from intelligence.features.behaviour import account_features, isolation_forest_score, passthrough_features, pct_rank
from intelligence.graph.signals import build_graph, structural_signals
from intelligence.risk.tamr import explain, fuse, group_networks, network_risk
from intelligence.temporal.chains import chain_evidence, evidence_edges, find_chains


def run(tx: pd.DataFrame, chain_kw: dict | None = None, pt_window_s: float = 12 * 3600) -> dict:
    """chain_kw: window_s, min_ratio, min_amount, max_depth (see temporal/chains.py)."""
    G = build_graph(tx)
    feats = account_features(tx)
    pt = passthrough_features(tx, window_s=pt_window_s)
    depth, pred, cyc_edges = find_chains(tx, **(chain_kw or {}))
    ev_depth, ev_path, ev_cycle = chain_evidence(tx, depth, pred, cyc_edges)
    sg, comms = structural_signals(G, set(ev_cycle), betweenness_k=300 if G.number_of_edges() < 200_000 else 80)
    df = feats.join(pt).join(sg)
    df["Sb"] = isolation_forest_score(feats)
    # St: pass-through speed (needs >=3 forwarded incoming transfers to count fully)
    df["St"] = 100 * df["fwd_frac"].fillna(0) * (df["fwd_n"].fillna(0).clip(upper=3) / 3)
    # Sf: longest observed forwarding chain through the account (2 hops=25 ... 6 hops=100)
    df["Sf"] = pd.Series({a: min(100.0, 25.0 * (d - 1)) for a, d in ev_depth.items()})
    df = fuse(df)
    nets = group_networks(G, df["R"], evidence_edges(tx, depth, pred))
    networks = sorted((network_risk(G, m, df["R"]) for m in nets), key=lambda n: -n["risk"])
    for i, n in enumerate(networks):
        n["network_id"] = f"NET{i+1:03d}"
    return {"graph": G, "scores": df, "networks": networks, "ev_path": ev_path, "ev_cycle": ev_cycle,
            "ev_depth": ev_depth, "communities": comms, "explain": lambda a: explain(df.loc[a], ev_depth, ev_cycle)}
