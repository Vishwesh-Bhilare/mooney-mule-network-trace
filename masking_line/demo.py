"""End-to-end demo on generated SYNTHETIC data dressed up as a bank export (12-digit account numbers,
UTR transaction ids, names/phone/IFSC columns). Shows the whole line and checks the round trip."""
from __future__ import annotations

import os
from pathlib import Path

import numpy as np
import pandas as pd

from intelligence.ingestion.generator import generate
from intelligence.ingestion.loader import normalise
from intelligence.pipeline import run as run_pipeline
from masking_line import jobs
from masking_line.vault import Vault

DEMO_PASSPHRASE = "demo-passphrase-not-secret"   # demo only; real use: TRACE_VAULT_PASSPHRASE or prompt


def _unique_ints(rng, n: int, hi: int) -> list[int]:
    out: set[int] = set()
    while len(out) < n:
        out.update(int(x) for x in rng.integers(0, hi, size=n - len(out) + 16))
    return list(out)[:n]


def make_raw_bank_export(seed: int = 7, **kw) -> pd.DataFrame:
    """Synthetic generator output re-labelled to look like a bank export. NOT real data."""
    tx, _acc, _gt = generate(seed=seed, **kw)
    rng = np.random.default_rng(seed)
    accts = sorted(set(tx.source_account) | set(tx.destination_account))
    nums = _unique_ints(rng, len(accts), 10 ** 12)
    acct_no = {a: f"{n:012d}" for a, n in zip(accts, nums)}          # 12 digits, zero-padded: some start with 0
    names = {a: f"Customer {int(rng.integers(10 ** 5, 10 ** 6))}" for a in accts}
    raw = pd.DataFrame({
        "Txn Ref": [f"UTR{i:012d}" for i in _unique_ints(rng, len(tx), 10 ** 12)],
        "Source Account": tx.source_account.map(acct_no), "Destination Account": tx.destination_account.map(acct_no),
        "Amount": tx.amount, "Timestamp": tx.timestamp, "Transaction Type": tx.transaction_type, "Channel": tx.channel,
        "Customer Name": tx.source_account.map(names), "Phone": "98" + tx.source_account.map(lambda a: acct_no[a][:8]),
        "IFSC": "XBNK0001234", "Narration": "salary march rent flat 4b"})
    return raw.rename(columns={"Txn Ref": "transaction_id"})


def run_demo(out: Path) -> None:
    out.mkdir(parents=True, exist_ok=True)
    os.environ.setdefault("TRACE_VAULT_PASSPHRASE", DEMO_PASSPHRASE)
    bank, trace = out / "bank", out / "trace"
    raw = make_raw_bank_export()
    raw_path = bank / "raw_export.csv"
    bank.mkdir(exist_ok=True)
    raw.to_csv(raw_path, index=False)
    print(f"[bank ] raw export: {len(raw):,} rows, columns {list(raw.columns)}")
    print(f"        example row: {pd.read_csv(raw_path, dtype=str).iloc[0].to_dict()}")

    m = jobs.mask_file(str(raw_path), str(bank / "to_send"), os.environ["TRACE_VAULT_PASSPHRASE"],
                       vault_path=str(bank / "vault.enc"))
    masked = pd.read_csv(bank / "to_send" / jobs.MASKED_CSV, dtype=str)
    print(f"[bank ] masked: dropped columns {m['masking']['dropped_columns']}, tokenised {m['masking']['tokenised']}, leak check passed")
    print(f"        same row, masked: {masked.iloc[0].to_dict()}")

    r = jobs.analyse_file(str(bank / "to_send" / jobs.MASKED_CSV), str(trace), m["job_id"])
    print(f"[trace] analysed masked data only: {r['report']['summary']['networks_flagged']} networks flagged")

    u = jobs.unmask_report_file(str(trace / f"{jobs.REPORT_MASKED}.json"), m["vault_path"],
                                os.environ["TRACE_VAULT_PASSPHRASE"], str(bank / "result"))
    print(f"[bank ] un-masked report: {u['tokens_replaced']:,} tokens replaced")

    # proof: same networks as running the pipeline directly on the raw data (bank-side check; needs the vault)
    vault = Vault.load(bank / "vault.enc", os.environ["TRACE_VAULT_PASSPHRASE"])
    direct = run_pipeline(normalise(raw.rename(columns={
        "Source Account": "source_account", "Destination Account": "destination_account",
        "Amount": "amount", "Timestamp": "timestamp", "Transaction Type": "transaction_type",
        "Channel": "channel"}))[0])
    got = {frozenset(vault.real_for(a) for a in n["members"]): n["risk"] for n in r["res"]["networks"]}
    want = {frozenset(n["members"]): n["risk"] for n in direct["networks"]}
    same = got.keys() & want.keys()
    drift = max((abs(got[k] - want[k]) for k in same), default=0.0)
    print(f"[check] vs. running TRACE directly on the raw data: {len(same)} of {len(want)} networks have identical members; "
          f"max network-risk difference {drift:.2f} points (Sg and Sb depend on account order, which tokens change)")
    print(f"        files in {out}")
