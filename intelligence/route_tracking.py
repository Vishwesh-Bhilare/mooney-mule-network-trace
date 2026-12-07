"""Route tracking on an analysed account graph: select a path, track it down.

A scammer does not take scammed funds directly into their main account. The
money is sent through other people's bank accounts — money mules, who may be
witting accomplices or unwitting victims; the accounts in the graph are NOT
presumed to be owned by the scammer. What makes a route mule-like is observable
structure: funds arriving and being re-sent quickly, nearly intact, through
intermediary accounts, often in time-linked chains, before reaching an end
account.

The analyst selects a route on the graph (every node is a bank account):

  * explicitly — click accounts in order, or
  * by endpoints — pick a source and a destination and let the tracker find
    the observed path between them (time-ordered first, then static shortest).

Explicit selections with gaps are bridged through observed transfers where
possible ("tracks it down"), and the result expands one/two steps beyond the
selection — who funded the source, and where the destination sent funds next —
because a mule trail rarely starts or ends where you clicked.

Scoring reuses the live pipeline's outputs (per-account TAMR Sg/Sb/St/Sf,
pass-through dwell) plus route-level chain/conservation evidence. It ranks
routes for review; it never attributes specific funds (money is fungible) and
never labels an account holder a criminal — mules are often victims.
"""
from __future__ import annotations

import math

import networkx as nx
import numpy as np
import pandas as pd

from intelligence.graph.signals import build_graph
from intelligence.temporal.chains import find_chains
from intelligence.temporal.paths import find_paths

WEIGHTS = {"intermediary_risk": 0.30, "chain": 0.20, "passthrough": 0.20,
           "dwell": 0.10, "structure": 0.10, "conservation": 0.05, "amount": 0.05}


def _f(v, default=0.0):
    try:
        v = float(v)
    except (TypeError, ValueError):
        return default
    return default if math.isnan(v) else v


def _amount_score(amount: float) -> float:
    if amount <= 1000:
        return 0.0
    return max(0.0, min(100.0, 100.0 * (math.log10(amount) - 3.0) / (math.log10(5_000_000) - 3.0)))


def _iso(ts) -> str | None:
    if ts is None or (isinstance(ts, float) and math.isnan(ts)):
        return None
    return pd.Timestamp(ts).isoformat()


def _node_seq(temporal_path: dict) -> list[str]:
    seq = [temporal_path["transfers"][0]["from"]] if temporal_path["transfers"] else []
    return seq + [t["to"] for t in temporal_path["transfers"]]


def _resolve(requested, tx, G, accounts):
    """Return (final_path, resolution, bridged, missing)."""
    bridged, missing = [], []
    if isinstance(requested, tuple):  # (source, destination) endpoints
        src, dst = requested
        temporal = find_paths(tx, src, dst, max_hops=6)
        if temporal:
            return _node_seq(temporal[0]), "Path confirmed in the actual transfers", bridged, missing
        if nx.has_path(G, src, dst):
            return nx.shortest_path(G, src, dst), "Connected through observed transfers", bridged, missing
        raise ValueError(f"No observed path from {src} to {dst} in this analysis (checked 6 hops, time-ordered and static).")

    final = [requested[0]]
    for a, b in zip(requested, requested[1:]):
        if a == b:
            continue
        if G.has_edge(a, b):
            final.append(b)
            continue
        seq, method = None, None
        temporal = find_paths(tx, a, b, max_hops=6)
        if temporal:
            seq, method = _node_seq(temporal[0]), "time-ordered"
        elif nx.has_path(G, a, b):
            seq, method = nx.shortest_path(G, a, b), "static"
        if seq:
            bridged.append({"from": a, "to": b, "via": seq[1:-1], "method": method})
            final.extend(seq[1:])
        else:
            missing.append([a, b])
            final.append(b)
    # drop consecutive duplicates introduced by bridging
    deduped = [final[0]]
    for n in final[1:]:
        if n != deduped[-1]:
            deduped.append(n)
    return deduped, "Your selected route" + (" — gaps connected through observed transfers" if bridged else ""), bridged, missing


def _expand(G, start, forward: bool, scores, exclude: set, max_depth=2, cap=20):
    """Accounts beyond the route: funders of the source (reverse) or onward
    recipients of the destination (forward), BFS layered by distance."""
    seen = set(exclude) | {start}
    out, frontier = [], [start]
    for dist in range(1, max_depth + 1):
        nxt = []
        for node in frontier:
            nbrs = G.successors(node) if forward else G.predecessors(node)
            for nb in nbrs:
                if nb in seen:
                    continue
                seen.add(nb)
                nxt.append(nb)
                edge = G[node][nb] if forward else G[nb][node]
                risk = _f(scores.loc[nb, "R"]) if nb in scores.index and "R" in scores else None
                out.append({"account_id": nb, "distance": dist, "via": node,
                            "amount": round(float(edge["amount"]), 2), "count": int(edge["count"]),
                            "risk": round(risk, 1) if risk is not None else None})
        frontier = nxt
    return sorted(out, key=lambda x: (x["distance"], -x["amount"]))[:cap]


def track_route(tx: pd.DataFrame, scores: pd.DataFrame, path: list[str] | None = None,
                source: str | None = None, destination: str | None = None) -> dict:
    """Track one selected route. Exactly one of `path` or source+destination."""
    G = build_graph(tx)
    accounts = set(G.nodes) | set(scores.index)
    if path is not None:
        if len(path) < 2:
            raise ValueError("Select at least 2 accounts for a route.")
        unknown = [a for a in path if a not in accounts]
        if unknown:
            raise ValueError(f"Unknown account(s) in this analysis: {', '.join(unknown)}")
        requested, mode = list(path), "path"
    else:
        if not source or not destination or source == destination:
            raise ValueError("Give a source and a different destination, or an explicit path.")
        unknown = [a for a in (source, destination) if a not in accounts]
        if unknown:
            raise ValueError(f"Unknown account(s) in this analysis: {', '.join(unknown)}")
        requested, mode = (source, destination), "endpoints"

    final, resolution, bridged, missing = _resolve(requested, tx, G, accounts)
    if len(final) < 2:
        raise ValueError("Route resolved to fewer than 2 accounts.")

    # Raw temporal-chain depth per account (same detector as the pipeline).
    tx_sorted = tx.sort_values("t") if "t" in tx.columns else tx
    depth, _pred, _cyc = find_chains(tx_sorted)
    raw_depth: dict[str, int] = {}
    edge_depth: dict[tuple, int] = {}
    for i, (s, d) in enumerate(zip(tx_sorted["source_account"], tx_sorted["destination_account"])):
        raw_depth[s] = max(raw_depth.get(s, 0), int(depth[i]))
        raw_depth[d] = max(raw_depth.get(d, 0), int(depth[i]))
        edge_depth[(s, d)] = max(edge_depth.get((s, d), 0), int(depth[i]))

    btw_pct = {}
    if "betweenness" in scores.columns:
        btw_pct = (scores["betweenness"].rank(pct=True) * 100).to_dict()

    def row(a):
        return scores.loc[a] if a in scores.index else None

    def col(a, name):
        r = row(a)
        if r is None or name not in scores.columns:
            return None
        v = r[name]
        return None if (v is None or (isinstance(v, float) and math.isnan(v))) else v

    hops = []
    for a, b in zip(final, final[1:]):
        sub = tx[(tx["source_account"] == a) & (tx["destination_account"] == b)].sort_values("timestamp") \
            if "timestamp" in tx.columns else tx[(tx["source_account"] == a) & (tx["destination_account"] == b)]
        transfers = [{"transaction_id": str(r.transaction_id), "amount": float(r.amount),
                      "timestamp": _iso(r.timestamp)} for r in sub.head(50).itertuples(index=False)]
        hops.append({"from": a, "to": b, "count": int(len(sub)),
                     "amount": round(float(sub["amount"].sum()), 2) if len(sub) else 0.0,
                     "first": _iso(sub["timestamp"].iloc[0]) if len(sub) else None,
                     "last": _iso(sub["timestamp"].iloc[-1]) if len(sub) else None,
                     "transfers": transfers, "transfers_truncated": len(sub) > 50,
                     "observed": bool(len(sub))})

    hop_in = {n: 0.0 for n in final}
    hop_out = {n: 0.0 for n in final}
    for h in hops:
        hop_out[h["from"]] += h["amount"]
        hop_in[h["to"]] += h["amount"]

    nodes = []
    for i, a in enumerate(final):
        role = "source" if i == 0 else "destination (end of route)" if i == len(final) - 1 else "intermediary account"
        comps = {}
        for k in ("Sg", "Sb", "St", "Sf"):
            v = col(a, k)
            comps[k] = round(_f(v), 1) if v is not None else None
        nodes.append({
            "account_id": a, "position": i + 1, "role": role,
            "risk": round(_f(col(a, "R")), 1),
            "components": comps,
            "community": (int(col(a, "community")) if col(a, "community") is not None else None),
            "route_in": round(hop_in[a], 2), "route_out": round(hop_out[a], 2),
            "retained_on_route": round(hop_in[a] - hop_out[a], 2) if hop_in[a] and hop_out[a] else 0.0,
            "chain_depth": int(raw_depth.get(a, 0)),
            "fwd_frac": round(_f(col(a, "fwd_frac")), 4),
            "dwell_med_h": (round(_f(col(a, "dwell_med_h")), 2) if col(a, "dwell_med_h") is not None else None),
            "betweenness_pct": round(_f(btw_pct.get(a)), 1) if a in btw_pct else None,
        })

    intermediaries = [n for n in nodes if "intermediary" in n["role"]]
    # Chain evidence for THIS route: deepest linked transfer on its own hops
    # (an account's global chain depth would credit a direct hop for chains
    # elsewhere in the graph).
    longest_chain = max((edge_depth.get((h["from"], h["to"]), 0) for h in hops), default=0)
    chain_score = 0.0 if longest_chain <= 1 else min(100.0, 25.0 * (longest_chain - 1))
    st_score = max((_f(col(n["account_id"], "St")) for n in intermediaries), default=0.0)
    dwells = [n["dwell_med_h"] for n in intermediaries if n["dwell_med_h"] is not None]
    dwell_score = float(np.median([100.0 * math.exp(-d / 6.0) for d in dwells])) if dwells else 0.0

    def symmetry(n):
        top = max(n["route_in"], n["route_out"])
        return 100.0 * (1 - abs(n["route_in"] - n["route_out"]) / top) if top and n["route_in"] and n["route_out"] else 0.0

    conservation = max((symmetry(n) for n in intermediaries), default=0.0)
    breadth = 100.0 * (1 - 0.55 ** len(intermediaries)) if intermediaries else 0.0
    btw_score = max(((n["betweenness_pct"] or 0.0) for n in intermediaries), default=0.0)
    structure = 0.5 * breadth + 0.5 * btw_score if intermediaries else 0.0
    route_volume = next((h["amount"] for h in hops if h["amount"]), 0.0)
    raw = {
        "intermediary_risk": round(float(np.mean([n["risk"] for n in intermediaries])), 1) if intermediaries else 0.0,
        "chain": chain_score, "passthrough": float(st_score), "dwell": dwell_score,
        "structure": float(structure), "conservation": float(conservation),
        "amount": _amount_score(route_volume),
    }
    score = max(0.0, min(100.0, sum(WEIGHTS[k] * raw[k] for k in WEIGHTS)))
    band = "High priority" if score >= 70 else "Needs review" if score >= 50 else "Low"
    verdict = ("Strong money-mule route — funds pass through intermediary accounts in a way that "
               "would be flagged high priority for review."
               if band == "High priority" else
               "Mule-like route features — would be flagged for review before following the trail further."
               if band == "Needs review" else
               "This route looks like ordinary transfers — no strong pass-through mule pattern along it.")

    temporal_any = bool(find_paths(tx, final[0], final[-1], max_hops=min(6, len(final) - 1)))
    upstream = _expand(G, final[0], forward=False, scores=scores, exclude=set(final))
    downstream = _expand(G, final[-1], forward=True, scores=scores, exclude=set(final))
    factors = _factors(nodes, intermediaries, hops, longest_chain, dwells, conservation,
                       bridged, missing, upstream, downstream, temporal_any, final)
    span_h = None
    if hops and hops[0]["first"] and hops[-1]["last"]:
        span_h = round((pd.Timestamp(hops[-1]["last"]) - pd.Timestamp(hops[0]["first"])).total_seconds() / 3600, 2)

    return {
        "mode": mode, "requested_path": list(path) if path else None,
        "resolved_path": final, "resolution": resolution,
        "bridged_segments": bridged, "missing_hops": missing,
        "hops": hops, "accounts": nodes,
        "upstream": upstream, "downstream": downstream,
        "prediction": {
            "score": round(float(score), 1), "band": band, "verdict": verdict,
            "components": {k: {"score": round(float(raw[k]), 1), "weight": WEIGHTS[k],
                               "weighted": round(WEIGHTS[k] * raw[k], 1)} for k in WEIGHTS},
            "factors": factors,
        },
        "metrics": {
            "accounts": len(final), "intermediaries": len(intermediaries),
            "route_hops": len(final) - 1, "observed_hops": sum(h["observed"] for h in hops),
            "route_volume": round(route_volume, 2),
            "delivered_to_destination": round(hops[-1]["amount"], 2) if hops else 0.0,
            "retained_by_intermediaries": round(sum(n["retained_on_route"] for n in intermediaries), 2),
            "longest_chain_hops": int(longest_chain),
            "temporal_path_found": temporal_any, "span_hours": span_h,
            "median_dwell_hours": round(float(np.median(dwells)), 2) if dwells else None,
        },
        "caveat": "Observed transfers along the selected route — not attribution of specific funds. "
                  "Intermediary account holders may be unwitting mules or ordinary customers; "
                  "scores rank routes for analyst review and are not findings of wrongdoing.",
    }


def _factors(nodes, intermediaries, hops, longest_chain, dwells, conservation,
             bridged, missing, upstream, downstream, temporal_any, final) -> list[str]:
    out = []
    if not intermediaries:
        out.append("No intermediary accounts: funds go straight from source to destination on this route — "
                   "however large the amount, there is no pass-through pattern here.")
        dest = nodes[-1]
        if dest["risk"] >= 70:
            out.append(f"The destination account itself is high-risk (score {dest['risk']:.0f}) — review the "
                       "account, even though this route has no mule intermediaries.")
    else:
        riskiest = max(intermediaries, key=lambda n: n["risk"])
        out.append(f"{len(intermediaries)} intermediary bank account(s) sit between source and destination. "
                   "They need not belong to any scammer — the pattern is funds passing through third-party "
                   f"accounts. Riskiest intermediary: {riskiest['account_id']} (score {riskiest['risk']:.0f}).")
        if longest_chain >= 3:
            out.append("Funds move through a chain of accounts in quick succession — the classic layering pattern.")
        elif not temporal_any:
            out.append("These accounts are connected, but the transfers don't line up as one continuous "
                       "movement — they may be separate, legitimate transfers.")
        busiest = max(intermediaries, key=lambda n: n["fwd_frac"])
        if busiest["fwd_frac"] > 0:
            out.append(f"{busiest['account_id']} passes on {busiest['fwd_frac']:.0%} of what it receives, within hours.")
        if conservation >= 95:
            out.append("Intermediaries pass on at least 95% of what arrives on this route — they keep almost "
                       "nothing, as pass-through mule accounts do.")
    for seg in bridged:
        out.append(f"No direct transfers {seg['from']} → {seg['to']}; the route connects via "
                   f"{', '.join(seg['via']) or 'intermediate accounts'} in the observed transfers.")
    for a, b in missing:
        out.append(f"No observed transfers {a} → {b} in this data — that hop, if it happened, is outside "
                   "the accounts/transfers shown here.")
    if upstream:
        top = upstream[0]
        out.append(f"The trail extends before the selected source: {top['account_id']} sent "
                   f"₹{top['amount']:,.0f} into {top['via']} (follow upstream to find where funds entered).")
    if downstream:
        top = downstream[0]
        out.append(f"The trail continues after the destination: {top['via']} sent ₹{top['amount']:,.0f} onward to "
                   f"{top['account_id']} — the end of your selection may not be the cash-out point.")
    if len(final) != len(set(final)):
        out.append("This route revisits an account — funds moving in a circle is itself a layering red flag.")
    return out
