"""Per-account behavioural features, temporal pass-through features, and Isolation Forest scoring.

Only information in the transaction table is used. Ground-truth labels are never read here.
Account age is deliberately NOT used as a feature.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest
from sklearn.preprocessing import StandardScaler


def pct_rank(s: pd.Series) -> pd.Series:
    return s.rank(pct=True, method="average") * 100


def account_features(tx: pd.DataFrame) -> pd.DataFrame:
    days = max((tx["t"].max() - tx["t"].min()) / 86400.0, 1.0)
    o = tx.groupby("source_account")["amount"].agg(out_n="count", out_sum="sum", out_mean="mean", out_std="std")
    o["out_cp"] = tx.groupby("source_account")["destination_account"].nunique()
    i = tx.groupby("destination_account")["amount"].agg(in_n="count", in_sum="sum", in_mean="mean", in_std="std")
    i["in_cp"] = tx.groupby("destination_account")["source_account"].nunique()
    f = o.join(i, how="outer").fillna(0.0)
    f["in_vel"] = f.in_n / days
    f["out_vel"] = f.out_n / days
    f["io_ratio"] = (f.in_n + 1) / (f.out_n + 1)
    f["vol_ratio"] = (f.in_sum + 1) / (f.out_sum + 1)
    f["degree"] = f.in_cp + f.out_cp
    # burst: max events in any 1h window
    ev = pd.concat([tx[["source_account", "t"]].rename(columns={"source_account": "a"}),
                    tx[["destination_account", "t"]].rename(columns={"destination_account": "a"})])
    burst = {}
    for a, g in ev.groupby("a"):
        ts = np.sort(g["t"].to_numpy())
        burst[a] = int((np.searchsorted(ts, ts + 3600, side="right") - np.arange(len(ts))).max())
    f["burst_1h"] = pd.Series(burst)
    f["burst_share"] = f.burst_1h / (f.in_n + f.out_n).clip(lower=1)
    return f


def passthrough_features(tx: pd.DataFrame, window_s: float = 12 * 3600):
    """Share of incoming volume re-sent (>= 80%, by volume) within the window; median dwell time."""
    res = {}
    out_by = {a: (g["t"].to_numpy(), g["amount"].to_numpy()) for a, g in tx.groupby("source_account")}
    for a, g in tx.groupby("destination_account"):
        if a not in out_by:
            continue
        ot, oa = out_by[a]
        order = np.argsort(ot)
        ot, oa = ot[order], oa[order]
        cum = np.concatenate([[0.0], np.cumsum(oa)])
        fwd_vol = fwd_n = 0
        dwell = []
        for t0, a0 in zip(g["t"].to_numpy(), g["amount"].to_numpy()):
            lo = np.searchsorted(ot, t0, side="right")
            hi = np.searchsorted(ot, t0 + window_s, side="right")
            if hi > lo and cum[hi] - cum[lo] >= 0.8 * a0:
                fwd_vol += a0
                fwd_n += 1
                dwell.append(ot[lo] - t0)
        res[a] = {"fwd_frac": fwd_vol / g["amount"].sum(), "fwd_n": fwd_n,
                  "dwell_med_h": float(np.median(dwell) / 3600) if dwell else np.nan}
    return pd.DataFrame.from_dict(res, orient="index")


def isolation_forest_score(f: pd.DataFrame, seed: int = 0) -> pd.Series:
    cols = ["in_vel", "out_vel", "in_mean", "out_mean", "in_std", "out_std", "in_cp", "out_cp",
            "io_ratio", "vol_ratio", "burst_1h", "burst_share", "degree"]
    X = np.log1p(f[cols].clip(lower=0))
    X = StandardScaler().fit_transform(X)
    m = IsolationForest(n_estimators=300, random_state=seed, contamination="auto").fit(X)
    raw = -m.score_samples(X)
    return pct_rank(pd.Series(raw, index=f.index))
