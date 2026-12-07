"""intelligence/graph/signals — graph construction & structural signals (Sg)."""
from __future__ import annotations

import pandas as pd
import pytest

from intelligence.graph.signals import build_graph, structural_signals

from tests.conftest import BASE, H


@pytest.fixture
def loop_tx(make_tx):
    seq = [("A", "B"), ("B", "C"), ("C", "D"), ("D", "A"), ("A", "B")]
    return make_tx([(f"T{i}", s, d, 50000, BASE + i * H) for i, (s, d) in enumerate(seq)])


class TestBuildGraph:
    def test_repeated_pair_is_aggregated(self, make_tx):
        tx = make_tx([("T0", "A", "B", 100, BASE),
                      ("T1", "A", "B", 250, BASE + H),
                      ("T2", "B", "A", 10, BASE + 2 * H)])
        G = build_graph(tx)
        edge = G["A"]["B"]
        assert edge["amount"] == 350 and edge["count"] == 2
        assert edge["first_t"] == pytest.approx(tx.loc[0, "t"])
        assert edge["last_t"] == pytest.approx(tx.loc[1, "t"])
        assert G["B"]["A"]["count"] == 1  # directed: reverse edge is separate

    def test_nodes_are_exactly_the_accounts_in_transactions(self, loop_tx):
        G = build_graph(loop_tx)
        assert set(G.nodes) == {"A", "B", "C", "D"}
        assert G.number_of_edges() == 4


class TestStructuralSignals:
    def test_cycle_members_get_the_cycle_component_of_sg(self, loop_tx):
        sg, _ = structural_signals(build_graph(loop_tx), cycle_accounts={"A", "B", "C", "D"})
        # Sg = 45*cycle + 30*pct(betweenness) + 25*pct(degree): cycle members >= 45
        assert (sg.loc[["A", "B", "C", "D"], "Sg"] >= 45).all()
        assert list(sg.loc[["A", "B", "C", "D"], "in_temporal_cycle"]) == [1.0] * 4

    def test_non_cycle_accounts_cannot_exceed_55_from_centrality_alone(self, loop_tx):
        sg, _ = structural_signals(build_graph(loop_tx), cycle_accounts=set())
        assert (sg["Sg"] <= 55).all()
        assert (sg["in_temporal_cycle"] == 0).all()

    def test_sg_stays_within_0_100(self, loop_tx):
        sg, _ = structural_signals(build_graph(loop_tx), cycle_accounts={"A"})
        assert sg["Sg"].between(0, 100).all()

    def test_communities_cover_all_nodes_with_consistent_sizes(self, loop_tx):
        sg, comms = structural_signals(build_graph(loop_tx), cycle_accounts=set())
        assert set().union(*comms) == {"A", "B", "C", "D"}
        assert sg["community"].notna().all()
        for _, grp in sg.groupby("community"):
            assert grp["community_size"].iloc[0] == len(grp)

    def test_mid_chain_account_has_highest_betweenness(self, make_tx):
        tx = make_tx([("T0", "A", "B", 100, BASE), ("T1", "B", "C", 100, BASE + H),
                      ("T2", "C", "D", 100, BASE + 2 * H)])
        sg, _ = structural_signals(build_graph(tx), cycle_accounts=set())
        assert sg.loc["A", "betweenness"] == 0
        assert sg.loc["B", "betweenness"] > 0

    def test_deterministic_for_fixed_seed(self, loop_tx):
        G = build_graph(loop_tx)
        sg1, _ = structural_signals(G, {"A"}, seed=1)
        sg2, _ = structural_signals(G, {"A"}, seed=1)
        pd.testing.assert_frame_equal(sg1.sort_index(), sg2.sort_index())
