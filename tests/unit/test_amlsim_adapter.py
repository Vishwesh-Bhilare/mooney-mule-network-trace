"""intelligence/ingestion/amlsim_adapter — AMLSim -> canonical TRACE format."""
from __future__ import annotations

import json

import pandas as pd
import pytest

from intelligence.ingestion.amlsim_adapter import START, _bool, convert

CANONICAL = ["transaction_id", "source_account", "destination_account",
             "amount", "timestamp", "transaction_type", "channel"]


@pytest.fixture
def raw_dir(tmp_path):
    """Tiny AMLSim-shaped raw dataset.

    Alert 1 (fan-in, fraud) touches A1,A2,A3; alert 2 (fan-out, fraud) touches
    A1,A4 — so A1 belongs to two rings. Alert 3 is a non-fraud hard negative.
    """
    raw = tmp_path / "raw"
    raw.mkdir()
    pd.DataFrame([
        {"TX_ID": 1, "TIMESTAMP": 0, "SENDER_ACCOUNT_ID": 1, "RECEIVER_ACCOUNT_ID": 2,
         "TX_AMOUNT": 5000.0, "TX_TYPE": "PAYMENT", "ALERT_ID": 1},
        {"TX_ID": 2, "TIMESTAMP": 1, "SENDER_ACCOUNT_ID": 3, "RECEIVER_ACCOUNT_ID": 2,
         "TX_AMOUNT": 6000.0, "TX_TYPE": "PAYMENT", "ALERT_ID": 1},
        {"TX_ID": 3, "TIMESTAMP": 2, "SENDER_ACCOUNT_ID": 1, "RECEIVER_ACCOUNT_ID": 4,
         "TX_AMOUNT": 7000.0, "TX_TYPE": "TRANSFER", "ALERT_ID": 2},
        {"TX_ID": 4, "TIMESTAMP": 3, "SENDER_ACCOUNT_ID": 9, "RECEIVER_ACCOUNT_ID": 10,
         "TX_AMOUNT": 8000.0, "TX_TYPE": "PAYMENT", "ALERT_ID": 3},
    ]).to_csv(raw / "transactions.csv", index=False)
    pd.DataFrame([
        {"ACCOUNT_ID": 1, "ACCOUNT_TYPE": "consumer", "IS_FRAUD": "True"},
        {"ACCOUNT_ID": 2, "ACCOUNT_TYPE": "consumer", "IS_FRAUD": "True"},
        {"ACCOUNT_ID": 9, "ACCOUNT_TYPE": "corporate", "IS_FRAUD": "False"},
    ]).to_csv(raw / "accounts.csv", index=False)
    pd.DataFrame([
        {"ALERT_ID": 1, "ALERT_TYPE": "fan_in", "IS_FRAUD": "True"},
        {"ALERT_ID": 1, "ALERT_TYPE": "fan_in", "IS_FRAUD": "True"},  # duplicate row
        {"ALERT_ID": 2, "ALERT_TYPE": "fan_out", "IS_FRAUD": "1"},
        {"ALERT_ID": 3, "ALERT_TYPE": "fan_out", "IS_FRAUD": "False"},
    ]).to_csv(raw / "alerts.csv", index=False)
    return raw


class TestBoolParsing:
    @pytest.mark.parametrize("value", ["true", "True", "TRUE", "1", "t", "yes", " yes "])
    def test_truthy_spellings(self, value):
        assert _bool(pd.Series([value])).iloc[0]

    @pytest.mark.parametrize("value", ["false", "False", "0", "no", "", "maybe"])
    def test_falsy_spellings(self, value):
        assert not _bool(pd.Series([value])).iloc[0]


class TestConvert:
    def test_canonical_transactions_with_prefixes(self, raw_dir, tmp_path):
        out = tmp_path / "out"
        convert(str(raw_dir), str(out))
        tx = pd.read_csv(out / "transactions.csv")
        assert list(tx.columns) == CANONICAL
        assert list(tx["transaction_id"]) == ["TX1", "TX2", "TX3", "TX4"]
        assert list(tx["source_account"]) == ["A1", "A3", "A1", "A9"]
        assert list(tx["destination_account"]) == ["A2", "A2", "A4", "A10"]
        assert (tx["channel"] == "AMLSIM").all()
        assert list(tx["transaction_type"]) == ["PAYMENT", "PAYMENT", "TRANSFER", "PAYMENT"]

    def test_step_timestamps_map_with_assumed_step_hours(self, raw_dir, tmp_path):
        out = tmp_path / "out"
        convert(str(raw_dir), str(out), step_hours=24.0)
        ts = pd.to_datetime(pd.read_csv(out / "transactions.csv")["timestamp"])
        assert ts.iloc[0] == START
        assert ts.iloc[2] == START + pd.Timedelta(days=2)

        out_h = tmp_path / "out_h"
        convert(str(raw_dir), str(out_h), step_hours=1.0)
        ts_h = pd.to_datetime(pd.read_csv(out_h / "transactions.csv")["timestamp"])
        assert ts_h.iloc[2] == START + pd.Timedelta(hours=2)

    def test_custom_prefix(self, raw_dir, tmp_path):
        out = tmp_path / "out"
        convert(str(raw_dir), str(out), prefix="B")
        tx = pd.read_csv(out / "transactions.csv")
        assert tx["source_account"].iloc[0] == "B1"

    def test_ground_truth_contains_only_fraud_alert_members(self, raw_dir, tmp_path):
        out = tmp_path / "out"
        convert(str(raw_dir), str(out))
        gt = json.loads((out / "ground_truth.json").read_text())
        # fraud alerts 1+2 -> accounts A1,A2,A3,A4 ; non-fraud A9/A10 excluded
        assert set(gt) == {"A1", "A2", "A3", "A4"}
        assert gt["A2"]["ring_ids"] == ["ALERT1-fan_in"]
        assert gt["A2"]["pattern"] == "fan_in"

    def test_account_in_multiple_fraud_alerts_gets_multiple_ring_ids(self, raw_dir, tmp_path):
        out = tmp_path / "out"
        convert(str(raw_dir), str(out))
        gt = json.loads((out / "ground_truth.json").read_text())
        assert gt["A1"]["ring_ids"] == ["ALERT1-fan_in", "ALERT2-fan_out"]
        assert gt["A1"]["ring_id"] == "ALERT1-fan_in"  # first ring is primary

    def test_accounts_file_is_prefixed(self, raw_dir, tmp_path):
        out = tmp_path / "out"
        convert(str(raw_dir), str(out))
        acc = pd.read_csv(out / "accounts.csv")
        assert list(acc["account_id"]) == ["A1", "A2", "A9"]
        assert list(acc["account_type"]) == ["consumer", "consumer", "corporate"]

    def test_summary_counts(self, raw_dir, tmp_path):
        out = tmp_path / "out"
        summary = convert(str(raw_dir), str(out))
        assert summary["transactions"] == 4
        assert summary["accounts"] == 3
        assert summary["fraud_alert_groups"] == 2
        assert summary["non_fraud_alert_groups"] == 1
        assert summary["ground_truth_accounts"] == 4
        assert summary["ground_truth_rings"] == 2
        assert summary["accounts_in_multiple_rings"] == 1
        assert summary["assumed_step_hours"] == 24.0
        assert summary["timestamp_steps"] == {"min": 0.0, "max": 3.0, "unique": 4}
        assert set(summary["amount_quantiles"]) == {"0.05", "0.25", "0.5", "0.75", "0.95", "0.99"}
        on_disk = json.loads((out / "summary.json").read_text())
        assert on_disk["transactions"] == 4
