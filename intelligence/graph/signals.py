"""Graph construction and structural signals (Louvain, betweenness, degree, components)."""
from __future__ import annotations

import networkx as nx
import pandas as pd

from intelligence.features.behaviour import pct_rank


def build_graph(tx: pd.DataFrame) -> nx.DiGraph:
    agg = tx.groupby(["source_account", "destination_account"]).agg(
        amount=("amount", "sum"), count=("amount", "size"), first_t=("t", "min"), last_t=("t", "max")).reset_index()
    G = nx.DiGraph()
    for r in agg.itertuples(index=False):
        G.add_edge(r.source_account, r.destination_account, amount=r.amount, count=r.count, first_t=r.first_t, last_t=r.last_t)
    return G


def structural_signals(G: nx.DiGraph, cycle_accounts: set[str], seed: int = 1, betweenness_k: int = 300) -> pd.DataFrame:
    U = nx.Graph()
    for u, v, d in G.edges(data=True):
        w = d["count"] + (U[u][v]["weight"] if U.has_edge(u, v) else 0)
        U.add_edge(u, v, weight=w)
    comms = nx.community.louvain_communities(U, weight="weight", seed=seed)
    cid = {a: i for i, c in enumerate(comms) for a in c}
    csize = {i: len(c) for i, c in enumerate(comms)}
    btw = nx.betweenness_centrality(G, k=min(betweenness_k, len(G)), seed=seed)
    deg = nx.degree_centrality(G)
    df = pd.DataFrame({"betweenness": pd.Series(btw), "degree_c": pd.Series(deg)})
    df["community"] = pd.Series(cid)
    df["community_size"] = df["community"].map(csize)
    df["in_temporal_cycle"] = df.index.isin(cycle_accounts).astype(float)
    # Sg: structural risk in [0,100]. Hypothesis weights; hubs (marketplaces) deliberately score
    # high on centrality here, so structure alone is expected to produce false positives.
    df["Sg"] = (0.45 * 100 * df["in_temporal_cycle"] + 0.30 * pct_rank(df["betweenness"]) + 0.25 * pct_rank(df["degree_c"]))
    return df, comms
