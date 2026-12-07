"""intelligence/ingestion/loader.normalise — validation & normalisation."""
from __future__ import annotations

import pandas as pd
import pytest

from intelligence.ingestion.loader import REQUIRED, ValidationError, normalise

from tests.conftest import BASE


def base_df(**over):
    row = {"transaction_id": "TX1", "source_account": "A", "destination_account": "B",
           "amount": 1000, "timestamp": BASE}
    row.update(over)
    return pd.DataFrame([row])


class TestMissingColumns:
    @pytest.mark.parametrize("missing", REQUIRED)
    def test_each_required_column_is_enforced(self, missing):
        with pytest.raises(ValidationError, match="missing required columns"):
            normalise(base_df().drop(columns=[missing]))

    def test_error_lists_all_missing_columns(self):
        with pytest.raises(ValidationError) as exc:
            normalise(pd.DataFrame([{"transaction_id": "TX1"}]))
        assert issubclass(ValidationError, ValueError)
        for col in ["source_account", "destination_account", "amount", "timestamp"]:
            assert col in str(exc.value)


class TestNormalisation:
    def test_optional_columns_get_defaults(self):
        tx, report = normalise(base_df())
        assert tx.loc[0, "transaction_type"] == "TRANSFER"
        assert tx.loc[0, "channel"] == "UNKNOWN"
        assert report == {"rows_in": 1, "rejected": {}, "rows_out": 1}

    def test_provided_optional_columns_are_preserved(self):
        tx, _ = normalise(base_df(transaction_type="SALARY", channel="NEFT"))
        assert tx.loc[0, "transaction_type"] == "SALARY"
        assert tx.loc[0, "channel"] == "NEFT"

    def test_accounts_are_stripped_and_extra_columns_dropped_label_kept(self):
        tx, _ = normalise(base_df(source_account="  A ", destination_account=" B",
                                  label="mule", junk="x"))
        assert tx.loc[0, "source_account"] == "A"
        assert tx.loc[0, "destination_account"] == "B"
        assert tx.loc[0, "label"] == "mule"
        assert "junk" not in tx.columns

    def test_label_column_absent_when_not_supplied(self):
        tx, _ = normalise(base_df())
        assert "label" not in tx.columns

    def test_amount_strings_are_coerced_to_float(self):
        tx, _ = normalise(base_df(amount="1234.5"))
        assert tx.loc[0, "amount"] == 1234.5

    def test_rows_sorted_by_timestamp_then_id_and_index_reset(self):
        df = pd.DataFrame([
            {"transaction_id": "TX2", "source_account": "A", "destination_account": "B",
             "amount": 1, "timestamp": BASE + pd.Timedelta(hours=1)},
            {"transaction_id": "TX1", "source_account": "A", "destination_account": "B",
             "amount": 1, "timestamp": BASE},
            {"transaction_id": "TX0", "source_account": "A", "destination_account": "B",
             "amount": 1, "timestamp": BASE},
        ])
        tx, _ = normalise(df)
        assert list(tx["transaction_id"]) == ["TX0", "TX1", "TX2"]
        assert list(tx.index) == [0, 1, 2]

    def test_epoch_seconds_column_t(self):
        tx, _ = normalise(base_df())
        assert tx.loc[0, "t"] == pytest.approx((BASE - pd.Timestamp("1970-01-01")).total_seconds())


class TestRejections:
    def test_each_reject_reason_is_counted_never_silently_dropped(self):
        df = pd.DataFrame([
            # kept (first occurrence of TX1)
            {"transaction_id": "TX1", "source_account": " A ", "destination_account": "B",
             "amount": "100", "timestamp": BASE, "label": "kept"},
            # duplicate id -> rejected, first row wins
            {"transaction_id": "TX1", "source_account": "A", "destination_account": "C",
             "amount": 200, "timestamp": BASE},
            # self-transfer (after stripping)
            {"transaction_id": "TX2", "source_account": " A", "destination_account": "A ",
             "amount": 200, "timestamp": BASE},
            # non-positive amounts
            {"transaction_id": "TX3", "source_account": "A", "destination_account": "C",
             "amount": 0, "timestamp": BASE},
            {"transaction_id": "TX4", "source_account": "A", "destination_account": "C",
             "amount": -5, "timestamp": BASE},
            # unparseable amount / timestamp share one bucket
            {"transaction_id": "TX5", "source_account": "A", "destination_account": "C",
             "amount": "oops", "timestamp": BASE},
            {"transaction_id": "TX6", "source_account": "A", "destination_account": "C",
             "amount": 200, "timestamp": "not-a-date"},
        ])
        tx, report = normalise(df)
        assert report["rows_in"] == 7
        assert report["rows_out"] == 1
        assert report["rejected"] == {
            "unparseable timestamp/amount": 2,
            "non-positive amount": 2,
            "self-transfer": 1,
            "duplicate transaction_id": 1,
        }
        assert tx.loc[0, "destination_account"] == "B"
        assert tx.loc[0, "label"] == "kept"

    def test_all_rows_rejected_returns_empty_frame_with_t_column(self):
        df = pd.DataFrame([
            {"transaction_id": "TX1", "source_account": "A", "destination_account": "A",
             "amount": 10, "timestamp": BASE},
            {"transaction_id": "TX2", "source_account": "A", "destination_account": "B",
             "amount": 0, "timestamp": BASE},
        ])
        tx, report = normalise(df)
        assert len(tx) == 0
        assert report["rows_out"] == 0
        assert "t" in tx.columns
        assert REQUIRED == ["transaction_id", "source_account", "destination_account",
                            "amount", "timestamp"]

    def test_empty_input_is_valid_and_reports_zero_rows(self):
        tx, report = normalise(pd.DataFrame(columns=REQUIRED))
        assert len(tx) == 0
        assert report == {"rows_in": 0, "rejected": {}, "rows_out": 0}
