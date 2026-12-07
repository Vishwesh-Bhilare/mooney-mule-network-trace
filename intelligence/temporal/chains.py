"""Time-respecting transfer chains and cycles (observed paths, NOT fund attribution).

A chain is a sequence of transfers u0->u1->...->uk where each hop starts after the previous
one arrived, within `window_s`, and moves an amount consistent with forwarding
(amount <= prev_amount * 1.02 and >= prev_amount * min_ratio; the lower bound allows splitting).
This is a bounded dynamic program over edges sorted by time: depth(e) = 1 + depth(best predecessor).
Money is fungible: a chain shows a consistent sequence of observed transfers, not proof that the
same funds moved.
"""
from __future__ import annotations

from collections import deque
from itertools import islice

import numpy as np
import pandas as pd


def find_chains(tx: pd.DataFrame, window_s: float = 6 * 3600, min_ratio: float = 0.4, max_depth: int = 6, max_pred: int = 60,
                min_amount: float = 2000.0):
    src = tx["source_account"].to_numpy()
    dst = tx["destination_account"].to_numpy()
    amt = tx["amount"].to_numpy()
    t = tx["t"].to_numpy()
    n = len(tx)
    depth = np.ones(n, dtype=np.int8)
    pred = np.full(n, -1, dtype=np.int64)
    incoming: dict[str, deque] = {}
    cycle_edges = []
    for i in range(n):
        if amt[i] < min_amount:  # only material transfers can be chain links
            continue
        u, v = src[i], dst[i]
        dq = incoming.get(u)
        if dq:
            while dq and dq[0][0] < t[i] - window_s:
                dq.popleft()
            best = -1
            for tc, j in islice(reversed(dq), max_pred):  # most recent first; ties keep the most recent
                if src[j] == v:  # immediate back-and-forth is not layering
                    continue
                if amt[i] <= amt[j] * 1.02 and amt[i] >= amt[j] * min_ratio and tc <= t[i]:
                    if best < 0 or depth[j] > depth[best]:
                        best = j
            if best >= 0:
                depth[i] = min(max_depth, depth[best] + 1)
                pred[i] = best
                # cycle check: walk back along best-predecessor chain. If an
                # earlier hop started at v (this hop's destination), the
                # sequence v -> ... -> u -> v is a loop. hops counts edges
                # before the current one, so hops >= 2 means a loop of >= 3
                # edges (a 3-account cycle A->B->C->A is caught here; the
                # 2-edge back-and-forth A->B->A never reaches this walk
                # because src == v predecessors are skipped above).
                k, hops = best, 1
                while k >= 0 and hops <= max_depth:
                    if src[k] == v and hops >= 2:
                        cycle_edges.append(i)
                        break
                    k = pred[k]
                    hops += 1
        incoming.setdefault(v, deque()).append((t[i], i))
    return depth, pred, cycle_edges


def chain_evidence(tx: pd.DataFrame, depth, pred, cycle_edges, min_hops: int = 3):
    """Per-account evidence: longest chain passing through the account, plus cycle membership."""
    ids = tx["transaction_id"].to_numpy()
    src = tx["source_account"].to_numpy()
    dst = tx["destination_account"].to_numpy()
    best_depth: dict[str, int] = {}
    best_path: dict[str, list[str]] = {}
    for i in np.flatnonzero(depth >= min_hops):
        path, k = [], i
        while k >= 0:
            path.append(k)
            k = pred[k]
        path.reverse()
        txids = [str(ids[k]) for k in path]
        for k in path:
            for acct in (src[k], dst[k]):
                if depth[i] > best_depth.get(acct, 0):
                    best_depth[acct] = int(depth[i])
                    best_path[acct] = txids
    cyc_accounts: dict[str, list[str]] = {}
    for i in cycle_edges:
        path, k = [], i
        while k >= 0:
            path.append(k)
            k = pred[k]
        path.reverse()
        txids = [str(ids[k]) for k in path]
        for k in path:
            for acct in (src[k], dst[k]):
                cyc_accounts.setdefault(acct, txids)
    return best_depth, best_path, cyc_accounts


def evidence_edges(tx: pd.DataFrame, depth, pred, min_depth: int = 3):
    """Transfers that belong to an observed forwarding chain of at least `min_depth` hops."""
    src = tx["source_account"].to_numpy()
    dst = tx["destination_account"].to_numpy()
    idx = set()
    for i in np.flatnonzero(depth >= min_depth):
        k = i
        while k >= 0 and k not in idx:
            idx.add(k)
            k = pred[k]
    return {(src[k], dst[k]) for k in idx}
