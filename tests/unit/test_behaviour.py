"""intelligence/features/behaviour — account features, pass-through, IsolationForest."""
from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from intelligence.features.behaviour import (
    account_features, isolation_forest_score, passthrough_features, pct_rank,
)

from tests.conftest import BASE, H, MIN


class TestPctRank:
    def test_ties_get_the_average_rank(self):
        s = pd.Series([10.0, 20.0, 20.0, 40.0])
        assert list(pct_rank(s)) == [25.0, 62.5, 62.5, 100.0]

    def test_range_is_open_at_zero_closed_at_100(self):
        s = pd.Series([3.0, 1.0, 2.0])
        r = pct_rank(s)
        assert r.min() > 0 and r.max() == 100.0


class TestAccountFeatures:
    @pytest.fixture
    def feats(self, make_tx):
        # 2-day span: A sends twice on day 0, receives once on day 2.
        tx = make_tx([("T0", "A", "B", 100, BASE),
                      ("T1", "A", "C", 300, BASE + H),
                      ("T2", "D", "A", 400, BASE + pd.Timedelta(days=2))])
        return account_features(tx)

    def test_counts_sums_means_and_counterparties(self, feats):
        a = feats.loc["A"]
        assert a["out_n"] == 2 and a["in_n"] == 1
        assert a["out_sum"] == 400 and a["in_sum"] == 400
        assert a["out_mean"] == 200 and a["in_mean"] == 400
        assert a["out_cp"] == 2 and a["in_cp"] == 1
        assert a["degree"] == 3

    def test_ratios_use_plus_one_smoothing(self, feats):
        a = feats.loc["A"]
        assert a["io_ratio"] == pytest.approx((1 + 1) / (2 + 1))
        assert a["vol_ratio"] == pytest.approx((400 + 1) / (400 + 1))

    def test_velocity_uses_whole_days_span_with_minimum_one_day(self, feats):
        assert feats.loc["A", "out_vel"] == pytest.approx(2 / 2)  # 2 outs / 2 days

    def test_send_only_and_receive_only_accounts_are_zero_filled(self, feats):
        assert feats.loc["B", "out_n"] == 0 and feats.loc["B", "in_n"] == 1
        assert feats.loc["D", "in_n"] == 0 and feats.loc["D", "out_n"] == 1

    def test_burst_counts_events_in_any_one_hour_window(self, make_tx):
        tx = make_tx([("T0", "A", "B", 100, BASE),
                      ("T1", "A", "C", 100, BASE + 10 * MIN),
                      ("T2", "A", "D", 100, BASE + 20 * MIN),
                      ("T3", "A", "E", 100, BASE + 3 * H),
                      ("T4", "X", "A", 100, BASE + pd.Timedelta(days=1))])
        f = account_features(tx)
        assert f.loc["A", "burst_1h"] == 3
        assert f.loc["A", "burst_share"] == pytest.approx(3 / 5)

    def test_burst_window_slides(self, make_tx):
        # events at 0, 30m, 61m: no single hour contains all three
        tx = make_tx([("T0", "A", "B", 100, BASE),
                      ("T1", "A", "C", 100, BASE + 30 * MIN),
                      ("T2", "A", "D", 100, BASE + 61 * MIN)])
        assert account_features(tx).loc["A", "burst_1h"] == 2


class TestPassthrough:
    def test_forwarded_within_window_counts_with_dwell(self, make_tx):
        tx = make_tx([("T0", "S", "M", 1000, BASE),
                      ("T1", "M", "T", 900, BASE + H),            # >=80% within 12h
                      ("T2", "S", "M", 1000, BASE + 20 * H),
                      ("T3", "M", "T", 900, BASE + 40 * H)])      # too late
        pt = passthrough_features(tx)
        assert pt.loc["M", "fwd_n"] == 1
        assert pt.loc["M", "fwd_frac"] == pytest.approx(0.5)
        assert pt.loc["M", "dwell_med_h"] == pytest.approx(1.0)

    def test_insufficient_forwarded_volume_does_not_count(self, make_tx):
        tx = make_tx([("T0", "S", "M", 1000, BASE),
                      ("T1", "M", "T", 500, BASE + H)])   # only 50% re-sent
        pt = passthrough_features(tx)
        assert pt.loc["M", "fwd_n"] == 0
        assert pt.loc["M", "fwd_frac"] == 0.0
        assert np.isnan(pt.loc["M", "dwell_med_h"])

    def test_outgoing_before_receipt_does_not_count(self, make_tx):
        tx = make_tx([("T0", "M", "T", 1000, BASE),
                      ("T1", "S", "M", 1000, BASE + H)])
        pt = passthrough_features(tx)
        assert pt.loc["M", "fwd_n"] == 0

    def test_account_that_never_sends_is_absent(self, make_tx):
        tx = make_tx([("T0", "S", "M", 1000, BASE), ("T1", "S", "N", 1000, BASE)])
        pt = passthrough_features(tx)
        assert "M" not in pt.index and "N" not in pt.index

    def test_one_outgoing_transfer_cannot_forward_many_incoming(self, make_tx):
        # Regression (double counting): ten incoming 1000s followed by a single
        # outgoing 1000. The naive window sum counted all ten as forwarded
        # (fwd_frac 1.0); FIFO allocation forwards only the first.
        rows = [(f"I{i}", "S", "M", 1000, BASE + i * 30 * MIN) for i in range(10)]
        rows.append(("O0", "M", "T", 1000, BASE + 6 * H))
        pt = passthrough_features(make_tx(rows))
        assert pt.loc["M", "fwd_n"] == 1
        assert pt.loc["M", "fwd_frac"] == pytest.approx(0.1)

    def test_window_parameter(self, make_tx):
        tx = make_tx([("T0", "S", "M", 1000, BASE),
                      ("T1", "M", "T", 900, BASE + 6 * H)])
        assert passthrough_features(tx).loc["M", "fwd_n"] == 1                # 12h default
        assert passthrough_features(tx, window_s=3600).loc["M", "fwd_n"] == 0  # 1h window


class TestIsolationForestScore:
    def test_scores_are_percentile_ranks(self, ring_tx):
        feats = account_features(ring_tx)
        scores = isolation_forest_score(feats)
        assert list(scores.index) == list(feats.index)
        assert scores.between(0, 100).all()
        assert scores.max() == pytest.approx(100.0)
        assert scores.min() > 0
        assert not scores.isna().any()

    def test_deterministic_for_a_fixed_seed(self, ring_tx):
        feats = account_features(ring_tx)
        a = isolation_forest_score(feats, seed=0)
        b = isolation_forest_score(feats, seed=0)
        pd.testing.assert_series_equal(a, b)
