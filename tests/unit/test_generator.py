"""intelligence/ingestion/generator — synthetic data & planted ground truth."""
from __future__ import annotations

import json

import pandas as pd
import pytest

from intelligence.ingestion.generator import START, generate, write

CANONICAL = ["transaction_id", "source_account", "destination_account",
             "amount", "timestamp", "transaction_type", "channel"]


@pytest.fixture(scope="module")
def small():
    return generate(seed=3, n_accounts=120, n_layering=2, n_cycle=1)


class TestGenerate:
    def test_canonical_schema_and_invariants(self, small):
        tx, _acc, _gt = small
        assert list(tx.columns) == CANONICAL
        assert tx["transaction_id"].is_unique
        assert tx["transaction_id"].str.match(r"TX\d{7}").all()
        assert (tx["source_account"] != tx["destination_account"]).all()
        assert (tx["amount"] > 0).all()

    def test_timestamps_within_generation_window(self, small):
        tx, _acc, _gt = small
        assert tx["timestamp"].min() >= START
        assert tx["timestamp"].max() < START + pd.Timedelta(days=30)

    def test_accounts_frame(self, small):
        _tx, acc, _gt = small
        assert len(acc) == 120
        assert acc["account_id"].is_unique
        assert set(acc["account_type"]) <= {"personal", "business", "marketplace", "payroll"}
        assert (acc["created_at"] <= START).all()

    def test_ground_truth_rings(self, small):
        tx, acc, gt = small
        assert gt  # layering + cycle rings planted
        ring_ids = {v["ring_id"] for v in gt.values()}
        assert ring_ids == {"R1-layering", "R2-layering", "R3-cycle"}
        assert {v["pattern"] for v in gt.values()} == {"layering", "cycle"}
        # every planted account is a real account that actually transacts
        assert set(gt) <= set(acc["account_id"])
        assert set(gt) <= (set(tx["source_account"]) | set(tx["destination_account"]))

    def test_deterministic_for_same_seed(self, small):
        tx2, acc2, gt2 = generate(seed=3, n_accounts=120, n_layering=2, n_cycle=1)
        tx, acc, gt = small
        pd.testing.assert_frame_equal(tx, tx2)
        pd.testing.assert_frame_equal(acc, acc2)
        assert gt == gt2

    def test_different_seed_gives_different_data(self, small):
        tx_other, _, _ = generate(seed=4, n_accounts=120, n_layering=2, n_cycle=1)
        assert not small[0].equals(tx_other)

    def test_zero_rings_gives_empty_ground_truth(self):
        tx, _acc, gt = generate(seed=1, n_accounts=50, n_layering=0, n_cycle=0)
        assert gt == {}
        assert len(tx) > 0  # background traffic only


class TestWrite:
    def test_write_produces_all_three_artifacts(self, tmp_path):
        tx, acc, gt = write(str(tmp_path / "ds"), seed=5, n_accounts=80,
                            n_layering=1, n_cycle=1)
        tx_disk = pd.read_csv(tmp_path / "ds" / "transactions.csv")
        acc_disk = pd.read_csv(tmp_path / "ds" / "accounts.csv")
        gt_disk = json.loads((tmp_path / "ds" / "ground_truth.json").read_text())
        assert len(tx_disk) == len(tx)
        assert len(acc_disk) == len(acc) == 80
        assert gt_disk == gt
        assert set(gt_disk)  # planted mules present
