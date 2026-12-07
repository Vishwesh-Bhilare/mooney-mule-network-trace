"""Cyber-crime complaint report generated from the model prediction.

A flagged network (a ``NetworkAlert`` the TAMR pipeline already grouped as
mule-like) is turned into a report an admin employee can cross-verify before
filing a complaint. The ranking inside the report comes from a self-attention
transformer encoder over account tokens:

* one token per account in the flagged network (never the full graph),
* token features are the stored TAMR prediction for that account
  (``R``, ``Sg``, ``Sb``, ``St``, ``Sf``) plus its volume share, forwarding
  chain depth and cycle membership in this analysis,
* one multi-head self-attention encoder layer (scaled dot-product attention,
  residual + LayerNorm, position-wise feed-forward) implemented in NumPy with
  deterministic seeded projections. It is *not* trained on labelled
  complaints: attention weights are computed from this network's features, so
  every number in the report can be recomputed and checked by the admin.

Attention tells the admin which accounts the model prediction attends to most
(highest ``attention_received`` / ``attention_influence``) and which account
pairs are most strongly linked; pairs are annotated with the real transfers
observed between them. The report is a draft for human verification — scores
rank accounts for review, they are not findings of wrongdoing, and account
*holders* (possible scammer or unwitting mule) must be identified from bank
KYC records, never inferred from the graph.
"""
from __future__ import annotations

import math

import numpy as np

FEATURE_NAMES = ["risk", "Sg", "Sb", "St", "Sf", "inflow_share", "outflow_share",
                 "chain_depth", "in_cycle", "degree_share"]
HIGH, REVIEW = 70.0, 50.0  # same cut-offs as the overview / viewer colours
N_HEADS = 2
_SEED = 42

CAVEATS = [
    "Scores rank accounts and networks for analyst review; they are not findings of wrongdoing.",
    "Chains and cycles are observed time-ordered transfer sequences, not attribution of specific funds (money is fungible).",
    "Graph patterns (hubs, cycles, pass-through) can also arise from legitimate activity such as marketplaces and payroll.",
    "The attention encoder is deterministic and untrained: its weights are computed from this network's TAMR features, not learned from labelled complaints.",
    "The primary subject is the account with the highest model risk + attention influence; the account holder's identity must be confirmed from bank KYC records.",
    "Filing records a complaint inside TRACE and produces the complaint pack; any freeze or action on a real bank account is taken by the bank / cyber cell on the filed complaint, not by TRACE.",
]

VERIFICATION_CHECKLIST = [
    {"key": "evidence_transactions_checked",
     "label": "Cross-checked the chain/cycle transaction IDs against the evidence timeline"},
    {"key": "amounts_checked",
     "label": "Verified internal amounts and each account's role (source / intermediary / destination) in the network view"},
    {"key": "legitimate_explanation_checked",
     "label": "Checked for a legitimate explanation (payroll, marketplace, agent banking) and recorded why it does or does not fit"},
    {"key": "holder_identity_checked",
     "label": "Confirmed the account holder's identity from bank KYC records (not inferred from the graph)"},
    {"key": "network_scope_checked",
     "label": "Confirmed this report covers only the flagged mule-like network, not the full transaction graph"},
]
REQUIRED_CHECKLIST_KEYS = [item["key"] for item in VERIFICATION_CHECKLIST]


def _f(v, default=0.0):
    try:
        v = float(v)
    except (TypeError, ValueError):
        return default
    return default if v is None or (isinstance(v, float) and math.isnan(v)) else v


def _r(v, n=4):
    return None if v is None else round(float(v), n)


def _features(accounts, edges):
    """Account tokens: TAMR prediction + in-network volume/degree shares."""
    total_in = sum(_f(a.get("in_sum")) for a in accounts) or 1.0
    total_out = sum(_f(a.get("out_sum")) for a in accounts) or 1.0
    degree = {a["account_id"]: 0.0 for a in accounts}
    for e in edges:
        degree[e["source"]] = degree.get(e["source"], 0.0) + _f(e.get("count"), 1)
        degree[e["target"]] = degree.get(e["target"], 0.0) + _f(e.get("count"), 1)
    max_degree = max(degree.values(), default=0.0) or 1.0
    X = []
    for a in accounts:
        comp = a.get("components") or {}
        X.append([
            _f(a.get("risk")) / 100.0,
            _f(comp.get("Sg")) / 100.0,
            _f(comp.get("Sb")) / 100.0,
            _f(comp.get("St")) / 100.0,
            _f(comp.get("Sf")) / 100.0,
            _f(a.get("in_sum")) / total_in,
            _f(a.get("out_sum")) / total_out,
            min(_f(a.get("ev_depth")) / 6.0, 1.0),
            1.0 if a.get("in_temporal_cycle") else 0.0,
            degree.get(a["account_id"], 0.0) / max_degree,
        ])
    return np.asarray(X, dtype=float)


def _softmax(z):
    z = z - z.max(axis=-1, keepdims=True)
    e = np.exp(z)
    return e / e.sum(axis=-1, keepdims=True)


def _layer_norm(x, eps=1e-6):
    mu = x.mean(axis=-1, keepdims=True)
    var = x.var(axis=-1, keepdims=True)
    return (x - mu) / np.sqrt(var + eps)


def _attention_encoder(X):
    """One multi-head self-attention encoder layer (NumPy, deterministic).

    Projections are seeded near-identity matrices, so attention stays a
    similarity over the account features while still exercising the full
    Q/K/V -> softmax(QK^T/sqrt(d)) -> output-projection path per head.
    Returns (embeddings, mean attention matrix over heads).
    """
    n, d = X.shape
    if d % N_HEADS:
        raise ValueError("feature dimension must be divisible by the head count")
    rng = np.random.default_rng(_SEED)
    head_dim = d // N_HEADS

    def proj():
        return np.eye(d) + 0.1 * rng.standard_normal((d, d)) / math.sqrt(d)

    Wq, Wk, Wv, Wo = proj(), proj(), proj(), proj()
    Q, K, V = X @ Wq, X @ Wk, X @ Wv
    heads_out, attentions = [], []
    for h in range(N_HEADS):
        s = slice(h * head_dim, (h + 1) * head_dim)
        attn = _softmax(Q[:, s] @ K[:, s].T / math.sqrt(head_dim))
        attentions.append(attn)
        heads_out.append(attn @ V[:, s])
    attn_out = np.concatenate(heads_out, axis=-1) @ Wo
    x = _layer_norm(X + attn_out)                                # residual + norm
    W1 = 0.1 * rng.standard_normal((d, 2 * d)) / math.sqrt(d)
    W2 = 0.1 * rng.standard_normal((2 * d, d)) / math.sqrt(2 * d)
    ff = np.maximum(x @ W1, 0.0) @ W2                            # position-wise FFN (ReLU)
    embeddings = _layer_norm(x + ff)
    return embeddings, np.mean(attentions, axis=0)


def build_attention_report(network, accounts, edges, evidence=None, timeline=None,
                           analysis_id=None, dataset_id=None) -> dict:
    """Build the complaint-report payload for one flagged network.

    ``accounts``: [{account_id, risk, components:{Sg,Sb,St,Sf}, factors,
    ev_depth, in_temporal_cycle, in_sum, out_sum}] for the network members.
    ``edges``: [{source, target, count, amount, transaction_ids}] inside it.
    """
    if not accounts:
        raise ValueError("cannot generate a report: the flagged network has no accounts")
    evidence = evidence or {"chains": [], "cycles": []}
    timeline = timeline or []
    ids = [a["account_id"] for a in accounts]
    X = _features(accounts, edges)
    embeddings, attn = _attention_encoder(X)
    received = attn.mean(axis=0) if len(ids) > 1 else np.ones(len(ids))
    max_received = float(received.max()) or 1.0

    edge_by_pair = {(e["source"], e["target"]): e for e in edges}
    out_accounts = []
    for i, a in enumerate(accounts):
        influence = 0.6 * (received[i] / max_received) * 100.0 + 0.4 * _f(a.get("risk"))
        out_accounts.append({
            **a,
            "attention_received": _r(received[i]),
            "attention_influence": round(float(influence), 2),
            "embedding": [round(float(v), 4) for v in embeddings[i]],
        })
    out_accounts.sort(key=lambda a: (-a["attention_influence"], -(a.get("risk") or 0), a["account_id"]))
    for rank, a in enumerate(out_accounts, start=1):
        a["influence_rank"] = rank
    primary = out_accounts[0]["account_id"]

    pairs = []
    for i, src in enumerate(ids):
        for j, dst in enumerate(ids):
            if i == j:
                continue
            e = edge_by_pair.get((src, dst))
            pairs.append({
                "from_account": src, "to_account": dst,
                "attention": _r(attn[i, j]),
                "observed_transfer": ({"count": int(e.get("count") or 0), "amount": _r(e.get("amount"), 2),
                                       "transaction_ids": list(e.get("transaction_ids") or [])}
                                      if e else None),
            })
    pairs.sort(key=lambda p: (-p["attention"], p["from_account"], p["to_account"]))
    observed_pairs = [p for p in pairs if p["observed_transfer"]]
    top_pair = (observed_pairs or pairs or [None])[0]

    risk = _f(network.get("risk"))
    band = "high priority" if risk >= HIGH else "needs review" if risk >= REVIEW else "watch"
    n_chains = len(evidence.get("chains") or [])
    n_cycles = len(evidence.get("cycles") or [])
    summary = (
        f"Model prediction: network {network.get('network_id')} scored {risk:.1f} ({band}) "
        f"over {network.get('size', len(ids))} accounts moving { _f(network.get('internal_volume')):,.0f} "
        f"inside the network ({_f(network.get('coordination')):.0f}% of outgoing money stays inside). "
        f"The self-attention encoder over the accounts' TAMR features attends most to {primary} "
        f"(influence {out_accounts[0]['attention_influence']:.1f}/100), "
        + (f"and the strongest attention-backed transfer is {top_pair['from_account']} -> {top_pair['to_account']} "
           f"({top_pair['observed_transfer']['count']} transfers, {top_pair['observed_transfer']['amount']:,.0f}). "
           if top_pair and top_pair["observed_transfer"] else
           "with no single dominant attention-backed transfer. ")
        + f"Evidence recorded in this analysis: {n_chains} forwarding chain(s) and {n_cycles} cycle(s). "
          f"Primary subject for the complaint: {primary} — holder identity to be confirmed from KYC before filing."
    )
    return {
        "model": {
            "kind": "multi-head self-attention transformer encoder (NumPy)",
            "layers": 1, "heads": N_HEADS, "d_model": int(X.shape[1]),
            "trained_on_labelled_complaints": False,
            "deterministic_seed": _SEED,
            "feature_names": FEATURE_NAMES,
            "method": ("One token per flagged-network account; features are its TAMR prediction "
                       "(R, Sg, Sb, St, Sf), inflow/outflow share, chain depth, cycle membership and "
                       "in-network degree. Scaled dot-product self-attention per head, residual + "
                       "LayerNorm, position-wise feed-forward. attention_influence = "
                       "0.6 * normalised attention received + 0.4 * account risk."),
        },
        "prediction": {
            "network_id": network.get("network_id"), "size": network.get("size", len(ids)),
            "risk": _r(risk, 2), "band": band,
            "mean_risk": _r(network.get("mean_risk"), 2), "p90_risk": _r(network.get("p90_risk"), 2),
            "coordination": _r(network.get("coordination"), 2),
            "internal_volume": _r(network.get("internal_volume"), 2),
        },
        "summary": summary,
        "primary_subject_account_id": primary,
        "accounts": out_accounts,
        "attention": {"account_ids": ids,
                      "matrix": [[_r(v) for v in row] for row in attn]},
        "top_attention_pairs": pairs[:10],
        "evidence": evidence,
        "timeline": timeline[:50],
        "timeline_total": len(timeline),
        "generated_from": {"analysis_id": analysis_id, "dataset_id": dataset_id,
                           "accounts": len(ids), "edges": len(edges),
                           "timeline_transfers": len(timeline)},
        "recommended_actions": [
            "Hold the flagged network's accounts in TRACE (stop further transfers being actioned in the demo) while the complaint is verified.",
            "Admin to cross-verify every checklist item against the network view and bank KYC records before filing.",
            "If verified, file this report as a cyber-crime complaint naming the primary subject account; the bank / cyber cell decides on action against the account holder or scammer.",
            "If cross-verification does not support the prediction, reject the report and release the holds with a recorded reason.",
        ],
        "verification_checklist": VERIFICATION_CHECKLIST,
        "caveats": CAVEATS,
    }
