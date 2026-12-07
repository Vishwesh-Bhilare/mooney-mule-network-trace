"""intelligence/risk/tamr — TAMR fusion, explanations, network grouping & risk."""
from __future__ import annotations

import networkx as nx
import numpy as np
import pandas as pd
import pytest

from intelligence.risk.tamr import W, explain, fuse, group_networks, network_risk


def signal_row(**kw):
    base = {"Sg": 0.0, "Sb": 0.0, "St": 0.0, "Sf": 0.0, "fwd_frac": 0.0, "fwd_n": 0}
    base.update(kw)
    name = base.pop("name", "acct")
    return pd.Series(base, name=name)


class TestFuse:
    def test_weighted_contributions_and_total(self):
        df = pd.DataFrame({"Sg": [100.0], "Sb": [0.0], "St": [50.0], "Sf": [50.0]}, index=["a"])
        out = fuse(df)
        assert out.loc["a", "c_Sg"] == pytest.approx(30.0)
        assert out.loc["a", "c_Sb"] == pytest.approx(0.0)
        assert out.loc["a", "c_St"] == pytest.approx(12.5)
        assert out.loc["a", "c_Sf"] == pytest.approx(10.0)
        assert out.loc["a", "R"] == pytest.approx(52.5)

    def test_weights_sum_to_one(self):
        assert sum(W.values()) == pytest.approx(1.0)
        assert W == {"Sg": 0.30, "Sb": 0.25, "St": 0.25, "Sf": 0.20}

    def test_signals_clipped_to_0_100_and_nan_treated_as_zero(self):
        df = pd.DataFrame({"Sg": [200.0, np.nan], "Sb": [50.0, 50.0],
                           "St": [-30.0, 50.0], "Sf": [50.0, 50.0]}, index=["hi", "nan"])
        out = fuse(df)
        assert out.loc["hi", "Sg"] == 100 and out.loc["hi", "St"] == 0
        assert out.loc["nan", "Sg"] == 0
        assert out["R"].between(0, 100).all()

    def test_all_max_signals_give_risk_100(self):
        df = pd.DataFrame({"Sg": [100.0], "Sb": [100.0], "St": [100.0], "Sf": [100.0]})
        assert fuse(df)["R"].iloc[0] == pytest.approx(100.0)

    def test_input_frame_is_not_mutated(self):
        df = pd.DataFrame({"Sg": [10.0], "Sb": [10.0], "St": [10.0], "Sf": [10.0]})
        cols_before = list(df.columns)
        fuse(df)
        assert list(df.columns) == cols_before


class TestExplain:
    def test_cycle_factor(self):
        row = signal_row(name="A")
        out = explain(row, {}, {"A": ["t1", "t2", "t3"]})
        assert out == ["Part of a time-respecting transfer cycle (3 transfers)"]

    def test_chain_factor_requires_depth_at_least_3(self):
        row = signal_row(name="A")
        assert explain(row, {"A": 2}, {}) == []
        out = explain(row, {"A": 4}, {})
        assert out == ["On a forwarding chain of 4 hops (observed paths, not fund attribution)"]

    def test_passthrough_factor_requires_both_frac_and_count(self):
        assert explain(signal_row(fwd_frac=0.8, fwd_n=2), {}, {}) == []   # too few
        assert explain(signal_row(fwd_frac=0.4, fwd_n=9), {}, {}) == []   # too little
        out = explain(signal_row(fwd_frac=0.8, fwd_n=5), {}, {})
        assert out == ["Re-sent 80% of incoming volume within 12h (5 incoming transfers)"]

    def test_behavioural_factor_states_percentile(self):
        out = explain(signal_row(Sb=95), {}, {})
        assert out == ["Behavioural profile in the top 5% most unusual (Isolation Forest)"]
        assert explain(signal_row(Sb=89), {}, {}) == []

    def test_structural_factor_suppressed_for_cycle_members(self):
        row = signal_row(name="A", Sg=95)
        assert explain(row, {}, {}) == ["High structural centrality (may also be legitimate hub behaviour)"]
        assert all("structural centrality" not in f
                   for f in explain(row, {}, {"A": ["t1"]}))

    def test_ordinary_account_has_no_factors(self):
        assert explain(signal_row(Sg=10, Sb=10), {"acct": 1}, {}) == []


def ten_scores():
    return pd.Series({f"A{i}": float(i * 10) for i in range(10)})


class TestGroupNetworks:
    def test_qualifying_component_is_returned(self):
        # hi = 90th pct (81), lo = 50th pct (45): component has a seed >= hi
        nets = group_networks(nx.DiGraph(), ten_scores(),
                              {("A8", "A9"), ("A9", "A7")},
                              high_q=0.9, low_q=0.5, min_size=3)
        assert nets == [{"A7", "A8", "A9"}]

    def test_component_below_min_size_is_dropped(self):
        nets = group_networks(nx.DiGraph(), ten_scores(), {("A8", "A9")},
                              high_q=0.9, low_q=0.5, min_size=3)
        assert nets == []

    def test_component_without_a_high_seed_is_dropped(self):
        # A5,A6,A7 sit between lo and hi — linked, but nobody seeds the network.
        nets = group_networks(nx.DiGraph(), ten_scores(),
                              {("A5", "A6"), ("A6", "A7")},
                              high_q=0.95, low_q=0.5, min_size=3)
        assert nets == []

    def test_accounts_below_low_threshold_break_links(self):
        # A4 (score 40 < lo) cannot link A9 to A8, so no component forms.
        nets = group_networks(nx.DiGraph(), ten_scores(),
                              {("A9", "A4"), ("A4", "A8")},
                              high_q=0.9, low_q=0.5, min_size=2)
        assert nets == []

    def test_plain_adjacency_without_evidence_forms_no_network(self):
        # group_networks only sees evidence_edges; empty evidence -> no networks,
        # even between the highest-scoring accounts.
        assert group_networks(nx.DiGraph(), ten_scores(), set(),
                              high_q=0.9, low_q=0.5, min_size=2) == []


class TestNetworkRisk:
    @pytest.fixture
    def graph(self):
        G = nx.DiGraph()
        G.add_edge("X", "Y", amount=100.0, count=1)
        G.add_edge("Y", "X", amount=50.0, count=1)
        G.add_edge("Y", "Z", amount=100.0, count=1)
        return G

    def test_risk_formula_mean_p90_coordination(self, graph):
        scores = pd.Series({"X": 80.0, "Y": 60.0, "Z": 0.0})
        n = network_risk(graph, {"X", "Y"}, scores)
        assert n["members"] == ["X", "Y"] and n["size"] == 2
        assert n["mean_risk"] == pytest.approx(70.0)
        assert n["p90_risk"] == pytest.approx(78.0)  # linear percentile of [60, 80]
        # internal 150 of 250 outgoing (Y->Z leaves the network) -> 60% coordination
        assert n["coordination"] == pytest.approx(60.0)
        assert n["internal_volume"] == pytest.approx(150.0)
        assert n["risk"] == pytest.approx(0.4 * 70 + 0.4 * 78 + 0.2 * 60)

    def test_fully_internal_network_coordinates_100(self, graph):
        scores = pd.Series({"X": 80.0, "Y": 60.0, "Z": 0.0})
        n = network_risk(graph, {"X", "Y", "Z"}, scores)
        assert n["coordination"] == pytest.approx(100.0)

    def test_member_with_no_outgoing_volume_has_zero_coordination(self, graph):
        # Z is not even in the graph's member subgraph for out_all purposes here:
        # an isolated scored account yields coordination 0, not a crash.
        scores = pd.Series({"W": 10.0})
        n = network_risk(graph, {"W"}, scores)
        assert n["coordination"] == 0.0
        assert n["risk"] == pytest.approx(0.4 * 10 + 0.4 * 10)
