"""intelligence/temporal/chains — time-respecting forwarding chains & cycles.

Defaults under test (chains.find_chains): 6h window, amount within
0.4x-1.02x of the incoming transfer, minimum amount 2000, depth cap 6.
"""
from __future__ import annotations

import pandas as pd
import pytest

from intelligence.temporal.chains import chain_evidence, evidence_edges, find_chains

from tests.conftest import BASE, H, MIN


def straight(make_tx, n_hops=4, amount=50000, gap=MIN * 30, start="A"):
    rows = [(f"T{i}", f"{start}{i}", f"{start}{i + 1}", amount, BASE + i * gap)
            for i in range(n_hops)]
    return find_chains(make_tx(rows))


class TestChainLinking:
    def test_straight_chain_depths_and_predecessors(self, make_tx):
        depth, pred, cycles = straight(make_tx)
        assert list(depth) == [1, 2, 3, 4]
        assert list(pred) == [-1, 0, 1, 2]
        assert cycles == []

    def test_hop_at_exactly_window_edge_still_links(self, make_tx):
        tx = make_tx([("T0", "A", "B", 50000, BASE),
                      ("T1", "B", "C", 49000, BASE + 6 * H)])
        depth, pred, _ = find_chains(tx)
        assert depth[1] == 2 and pred[1] == 0

    def test_hop_after_window_does_not_link(self, make_tx):
        tx = make_tx([("T0", "A", "B", 50000, BASE),
                      ("T1", "B", "C", 49000, BASE + 6 * H + pd.Timedelta(seconds=1))])
        depth, pred, _ = find_chains(tx)
        assert depth[1] == 1 and pred[1] == -1

    @pytest.mark.parametrize("amount,links", [
        (10200, True),    # exactly 1.02x of 10000
        (10300, False),   # above 1.02x — not a plausible forward
        (4000, True),     # exactly 0.4x of 10000 (split forwarding)
        (3900, False),    # below 0.4x
    ])
    def test_amount_ratio_bounds(self, make_tx, amount, links):
        tx = make_tx([("T0", "A", "B", 10000, BASE),
                      ("T1", "B", "C", amount, BASE + H)])
        depth, pred, _ = find_chains(tx)
        assert bool(pred[1] == 0) is links
        assert depth[1] == (2 if links else 1)

    def test_below_minimum_amount_cannot_be_a_chain_link(self, make_tx):
        # A->B is below the 2000 minimum: it never enters the incoming queue,
        # so B->C has no predecessor even though the amount ratio would fit.
        tx = make_tx([("T0", "A", "B", 1000, BASE),
                      ("T1", "B", "C", 900, BASE + H),
                      ("T2", "B", "D", 50000, BASE + H)])
        depth, pred, _ = find_chains(tx)
        assert list(pred) == [-1, -1, -1]

    def test_min_amount_parameter_can_be_lowered(self, make_tx):
        tx = make_tx([("T0", "A", "B", 1000, BASE),
                      ("T1", "B", "C", 900, BASE + H)])
        depth, pred, _ = find_chains(tx, min_amount=100.0)
        assert list(depth) == [1, 2] and pred[1] == 0

    def test_immediate_back_and_forth_is_not_layering(self, make_tx):
        # B->A straight after A->B: the only incoming edge to B came from A
        # itself, so it is skipped as a predecessor. A->C then links onto B->A.
        tx = make_tx([("T0", "A", "B", 50000, BASE),
                      ("T1", "B", "A", 49000, BASE + H),
                      ("T2", "A", "C", 48000, BASE + 2 * H)])
        depth, pred, _ = find_chains(tx)
        assert depth[1] == 1 and pred[1] == -1
        assert depth[2] == 2 and pred[2] == 1

    def test_depth_is_capped_at_max_depth(self, make_tx):
        depth, _, _ = straight(make_tx, n_hops=9)
        assert list(depth) == [1, 2, 3, 4, 5, 6, 6, 6, 6]

    def test_predecessor_must_not_occur_after_the_hop(self):
        # find_chains trusts the loader's chronological sort, but the tc <= t
        # guard must still reject a "predecessor" timestamped in the future.
        tx = pd.DataFrame([
            {"transaction_id": "T0", "source_account": "A", "destination_account": "B",
             "amount": 50000, "timestamp": BASE + 2 * H, "t": 1e9 + 7200},
            {"transaction_id": "T1", "source_account": "B", "destination_account": "C",
             "amount": 49000, "timestamp": BASE, "t": 1e9},
        ])
        depth, pred, _ = find_chains(tx)
        assert pred[1] == -1 and depth[1] == 1

    def test_window_parameter(self, make_tx):
        tx = make_tx([("T0", "A", "B", 50000, BASE),
                      ("T1", "B", "C", 49000, BASE + 10 * H)])
        assert find_chains(tx)[0][1] == 1
        assert find_chains(tx, window_s=12 * 3600)[0][1] == 2


class TestCycles:
    def test_four_account_loop_is_flagged_as_cycle(self, make_tx):
        seq = [("A", "B"), ("B", "C"), ("C", "D"), ("D", "A"), ("A", "B")]
        tx = make_tx([(f"T{i}", s, d, 50000 - 100 * i, BASE + i * H)
                      for i, (s, d) in enumerate(seq)])
        depth, pred, cycle_edges = find_chains(tx)
        assert cycle_edges  # the closing hops are cycle edges
        _, _, ev_cycle = chain_evidence(tx, depth, pred, cycle_edges)
        assert set(ev_cycle) == {"A", "B", "C", "D"}
        # first recorded cycle traversal is the opening loop, in order
        assert ev_cycle["A"] == ["T0", "T1", "T2", "T3"]

    @pytest.mark.xfail(
        reason="Known limitation: the walk-back cycle check requires hops>=3 "
               "before the start account reappears, so a tight 3-account loop "
               "A->B->C->A is never flagged (chains.py cycle check). "
               "4+ account loops (as planted by the generator) work.")
    def test_three_account_loop_is_flagged_as_cycle(self, make_tx):
        seq = [("A", "B"), ("B", "C"), ("C", "A"), ("A", "B"), ("B", "C")]
        tx = make_tx([(f"T{i}", s, d, 50000 - 100 * i, BASE + i * H)
                      for i, (s, d) in enumerate(seq)])
        _, _, cycle_edges = find_chains(tx)
        assert cycle_edges


class TestEvidence:
    def test_chain_evidence_best_depth_and_path(self, make_tx):
        tx = make_tx([(f"T{i}", s, d, 50000, BASE + i * H) for i, (s, d) in
                      enumerate([("A", "B"), ("B", "C"), ("C", "D"), ("D", "E")])] +
                     [("T9", "X", "Y", 50000, BASE)])
        depth, pred, cycles = find_chains(tx)
        best_depth, best_path, ev_cycle = chain_evidence(tx, depth, pred, cycles)
        assert best_depth == {"A": 4, "B": 4, "C": 4, "D": 4, "E": 4}
        assert best_path["C"] == ["T0", "T1", "T2", "T3"]  # chronological order
        assert ev_cycle == {}

    def test_two_hop_hops_are_below_evidence_threshold(self, make_tx):
        tx = make_tx([("T0", "A", "B", 50000, BASE), ("T1", "B", "C", 49000, BASE + H)])
        depth, pred, cycles = find_chains(tx)
        best_depth, _, _ = chain_evidence(tx, depth, pred, cycles)  # min_hops=3
        assert best_depth == {}

    def test_evidence_edges_only_from_deep_chains(self, make_tx):
        tx = make_tx([(f"T{i}", s, d, 50000, BASE + i * H) for i, (s, d) in
                      enumerate([("A", "B"), ("B", "C"), ("C", "D")])] +
                     [("T9", "X", "Y", 50000, BASE), ("T8", "Y", "Z", 49000, BASE + H)])
        depth, pred, _ = find_chains(tx)
        assert evidence_edges(tx, depth, pred) == {("A", "B"), ("B", "C"), ("C", "D")}
