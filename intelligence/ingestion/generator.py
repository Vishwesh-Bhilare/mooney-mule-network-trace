"""Synthetic AML-style transaction generator with planted mule networks.

IMPORTANT: this data is SYNTHETIC. It is a stand-in for IBM AMLSim output (not reachable
from this build environment) and must never be presented as real bank data. Ground truth
is written to a separate file so the detection pipeline never sees labels.

Planted patterns
- layering : victims -> collectors -> layer-2 -> layer-3 -> cash-out, forwarded within hours,
             amounts split and reduced by a small fee.
- cycle    : 4-5 mules circulate funds around a loop with a small decay per hop.
Hard negatives (legitimate structures that look "graph-suspicious")
- marketplace hubs (very high in-degree), payroll accounts (bursty high fan-out).
Camouflage: mules also make ordinary transactions.
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

START = pd.Timestamp("2026-01-01")


def generate(seed: int = 7, n_accounts: int = 2000, days: int = 30, n_layering: int = 4, n_cycle: int = 2):
    rng = np.random.default_rng(seed)
    ids = [f"ACC{i:05d}" for i in range(n_accounts)]
    types = rng.choice(["personal", "business", "marketplace", "payroll"], size=n_accounts, p=[0.80, 0.14, 0.04, 0.02])
    acc = pd.DataFrame({"account_id": ids, "account_type": types})
    acc["created_at"] = START - pd.to_timedelta(rng.integers(200, 3000, n_accounts), unit="D")
    hubs = acc.index[acc.account_type == "marketplace"].to_numpy()
    payrolls = acc.index[acc.account_type == "payroll"].to_numpy()
    normal = acc.index[acc.account_type.isin(["personal", "business"])].to_numpy()

    rows = []  # (src_idx, dst_idx, amount, ts, type, channel)

    def ts_random(n):
        day = rng.integers(0, days, n)
        sec = np.clip(rng.normal(13 * 3600, 4 * 3600, n), 0, 86399)
        return START + pd.to_timedelta(day, unit="D") + pd.to_timedelta(sec, unit="s")

    # legitimate background
    n_bg = n_accounts * 18
    src = rng.choice(normal, n_bg)
    to_hub = rng.random(n_bg) < 0.30
    dst = np.where(to_hub, rng.choice(hubs, n_bg), rng.choice(normal, n_bg))
    amt = np.round(rng.lognormal(6.6, 1.0, n_bg), 2)
    for s, d, a, t in zip(src, dst, amt, ts_random(n_bg)):
        if s != d:
            rows.append((s, d, a, t, "TRANSFER", rng.choice(["UPI", "IMPS", "NEFT"], p=[0.6, 0.3, 0.1])))
    # payroll bursts: salary day fan-out
    for p in payrolls:
        for day in (0, 28):
            for e in rng.choice(normal, 40, replace=False):
                rows.append((p, e, round(float(rng.uniform(15000, 60000)), 2),
                             START + pd.Timedelta(days=day, hours=10, minutes=int(rng.integers(0, 60))), "SALARY", "NEFT"))

    truth = {}  # idx -> (ring_id, pattern)
    pool = list(rng.permutation(normal))

    def take(n):
        out = [pool.pop() for _ in range(n)]
        return out

    def hop(u, v, amount, t, ch="IMPS"):
        rows.append((u, v, round(float(amount), 2), t, "TRANSFER", ch))

    for r in range(n_layering):
        rid = f"R{r+1}-layering"
        victims = take(int(rng.integers(4, 7)))
        coll, l2, l3, out = take(3), take(4), take(3), take(2)
        for grp in (coll, l2, l3, out):
            for a in grp:
                truth[a] = (rid, "layering")
        t0 = START + pd.Timedelta(days=int(rng.integers(3, days - 8)), hours=int(rng.integers(8, 14)))
        inflow = {c: [] for c in coll}
        for v in victims:
            for _ in range(int(rng.integers(2, 5))):
                c = coll[int(rng.integers(0, len(coll)))]
                a = rng.uniform(9000, 48000)
                t = t0 + pd.Timedelta(minutes=int(rng.integers(0, 1500)))
                hop(v, c, a, t, "UPI")
                inflow[c].append((t, a))
        # layer by layer: each account forwards received volume in `split` parts within 1-6h
        def layer(prev_inflow, prev_grp, next_grp):
            nxt = {d: [] for d in next_grp}
            for a in prev_grp:
                for (t, amount) in prev_inflow[a]:
                    for _ in range(2):
                        d = next_grp[int(rng.integers(0, len(next_grp)))]
                        tt = t + pd.Timedelta(minutes=int(rng.integers(40, 360)))
                        aa = amount * 0.5 * rng.uniform(0.9, 0.99)
                        hop(a, d, aa, tt)
                        nxt[d].append((tt, aa))
            return nxt
        f2 = layer(inflow, coll, l2)
        f3 = layer(f2, l2, l3)
        f4 = layer(f3, l3, out)
        # camouflage: ordinary behaviour for every ring member
        for a in coll + l2 + l3 + out:
            for _ in range(int(rng.integers(10, 26))):
                other = int(rng.choice(normal))
                if other != a:
                    t = ts_random(1)[0]
                    a_, b_ = (a, other) if rng.random() < 0.5 else (other, a)
                    rows.append((a_, b_, round(float(rng.lognormal(6.6, 1.0)), 2), t, "TRANSFER", "UPI"))

    for r in range(n_cycle):
        rid = f"R{n_layering+r+1}-cycle"
        loop = take(int(rng.integers(4, 6)))
        for a in loop:
            truth[a] = (rid, "cycle")
        victim = take(1)[0]
        t = START + pd.Timedelta(days=int(rng.integers(4, days - 6)), hours=9)
        amount = rng.uniform(40000, 90000)
        hop(victim, loop[0], amount, t, "NEFT")
        for _ in range(3):  # rounds
            for i in range(len(loop)):
                t = t + pd.Timedelta(minutes=int(rng.integers(60, 300)))
                amount *= rng.uniform(0.96, 0.99)
                hop(loop[i], loop[(i + 1) % len(loop)], amount, t)
        for a in loop:
            for _ in range(int(rng.integers(10, 26))):
                other = int(rng.choice(normal))
                if other != a:
                    a_, b_ = (a, other) if rng.random() < 0.5 else (other, a)
                    rows.append((a_, b_, round(float(rng.lognormal(6.6, 1.0)), 2), ts_random(1)[0], "TRANSFER", "UPI"))

    df = pd.DataFrame(rows, columns=["s", "d", "amount", "timestamp", "transaction_type", "channel"])
    df = df.sort_values("timestamp").reset_index(drop=True)
    df["transaction_id"] = [f"TX{i:07d}" for i in range(len(df))]
    df["source_account"] = [ids[i] for i in df.s]
    df["destination_account"] = [ids[i] for i in df.d]
    tx = df[["transaction_id", "source_account", "destination_account", "amount", "timestamp", "transaction_type", "channel"]]
    gt = {ids[i]: {"ring_id": r, "pattern": p} for i, (r, p) in truth.items()}
    return tx, acc, gt


def write(out_dir: str, **kw):
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    tx, acc, gt = generate(**kw)
    tx.to_csv(out / "transactions.csv", index=False)
    acc.to_csv(out / "accounts.csv", index=False)
    (out / "ground_truth.json").write_text(json.dumps(gt, indent=1))
    return tx, acc, gt


if __name__ == "__main__":
    tx, acc, gt = write("datasets/processed/synthetic_v1")
    print(len(tx), "transactions;", len(acc), "accounts;", len(gt), "planted mule accounts")
