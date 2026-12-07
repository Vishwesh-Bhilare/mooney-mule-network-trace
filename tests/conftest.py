"""Shared fixtures for the TRACE test suite.

Everything here is hermetic: hand-built mini datasets only — no PostgreSQL,
no Neo4j, no network, and no reading the committed synthetic dataset
(that is reserved for the slow end-to-end smoke test, `./run.sh test`).
"""
from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd
import pytest

# Make `intelligence` / `backend` importable when pytest is invoked from
# anywhere (the suite is normally run from the repo root, but be safe).
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from intelligence.ingestion.loader import normalise  # noqa: E402

BASE = pd.Timestamp("2026-01-01 09:00:00")
H = pd.Timedelta(hours=1)
MIN = pd.Timedelta(minutes=1)


def build_tx(rows: list[tuple]) -> pd.DataFrame:
    """Build a normalised transactions frame from (tid, src, dst, amount, ts) rows."""
    df = pd.DataFrame(rows, columns=[
        "transaction_id", "source_account", "destination_account", "amount", "timestamp"])
    tx, _report = normalise(df)
    return tx


@pytest.fixture
def make_tx():
    """Factory fixture: make_tx([(tid, src, dst, amount, ts), ...]) -> normalised df
    (sorted by timestamp/transaction_id, with the epoch-seconds `t` column)."""
    return build_tx


@pytest.fixture(scope="module")
def ring_tx() -> pd.DataFrame:
    """A tiny planted layering ring A->B->C->D->E, forwarded within an hour,
    repeated 3x (so pass-through needs its >=3 condition), plus 8 filler
    accounts cycling small (< chain minimum) amounts that never form chains."""
    rows: list[tuple] = []
    n = 0

    def add(src, dst, amount, ts):
        nonlocal n
        rows.append((f"TX{n:03d}", src, dst, amount, ts))
        n += 1

    amounts = [(50000, 49000, 48000, 47000)]
    for k in range(3):
        off = 10 * k * MIN
        a1, a2, a3, a4 = amounts[0]
        add("A", "B", a1, BASE + off)
        add("B", "C", a2, BASE + H + off)
        add("C", "D", a3, BASE + 2 * H + off)
        add("D", "E", a4, BASE + 3 * H + off)
    filler = [f"F{i}" for i in range(8)]
    for i, acct in enumerate(filler):
        nxt = filler[(i + 1) % 8]
        add(acct, nxt, 500 + 10 * i, BASE + pd.Timedelta(days=1, hours=i))
        add(nxt, acct, 700, BASE + pd.Timedelta(days=2, hours=i))
    return build_tx(rows)
