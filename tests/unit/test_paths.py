"""intelligence/temporal/paths.find_paths — bounded time-ordered path search."""
from __future__ import annotations

import pytest

from intelligence.temporal.paths import find_paths

from tests.conftest import BASE, H


@pytest.fixture
def graph_tx(make_tx):
    """A->B->C->D in hourly steps, a direct A->C shortcut later, B->A back-edge."""
    return make_tx([
        ("T0", "A", "B", 100, BASE),
        ("T1", "B", "C", 100, BASE + H),
        ("T2", "C", "D", 100, BASE + 2 * H),
        ("T3", "A", "C", 100, BASE + 5 * H),
        ("T4", "B", "A", 100, BASE + 2 * H),
    ])


def accounts_of(path):
    txs = path["transfers"]
    return [txs[0]["from"]] + [t["to"] for t in txs]


class TestFindPaths:
    def test_direct_path_shape(self, make_tx):
        tx = make_tx([("T0", "A", "B", 250, BASE)])
        paths = find_paths(tx, "A", "B")
        assert len(paths) == 1
        p = paths[0]
        assert p["hops"] == 1 and p["total_hours"] == 0.0
        assert p["transfers"] == [{"transaction_id": "T0", "from": "A", "to": "B",
                                   "amount": 250.0, "timestamp": str(BASE),
                                   "gap_hours_from_previous": None}]

    def test_multi_hop_path_with_gap_hours(self, graph_tx):
        paths = find_paths(graph_tx, "A", "D")
        assert len(paths) == 1
        p = paths[0]
        assert accounts_of(p) == ["A", "B", "C", "D"]
        assert p["hops"] == 3 and p["total_hours"] == 2.0
        assert [t["gap_hours_from_previous"] for t in p["transfers"]] == [None, 1.0, 1.0]

    def test_results_sorted_by_hops_then_duration(self, graph_tx):
        paths = find_paths(graph_tx, "A", "C")
        # direct (1 hop, starts 5h later) sorts before the 2-hop route
        assert [accounts_of(p) for p in paths] == [["A", "C"], ["A", "B", "C"]]

    def test_hop_outside_max_gap_is_excluded(self, make_tx):
        tx = make_tx([("T0", "A", "B", 100, BASE),
                      ("T1", "B", "C", 100, BASE + 25 * H)])
        assert find_paths(tx, "A", "C") == []                       # default gap 24h
        assert len(find_paths(tx, "A", "C", max_gap_s=26 * 3600)) == 1

    def test_hop_before_previous_hop_is_excluded(self, make_tx):
        # C->D happens *before* B->C, so no time-ordered A..D route exists.
        tx = make_tx([("T0", "A", "B", 100, BASE),
                      ("T1", "C", "D", 100, BASE + H // 2),
                      ("T2", "B", "C", 100, BASE + 2 * H)])
        assert find_paths(tx, "A", "D") == []

    def test_accounts_are_never_revisited(self, graph_tx):
        for p in find_paths(graph_tx, "A", "C", max_hops=5):
            accts = accounts_of(p)
            assert len(accts) == len(set(accts))

    def test_max_hops_bounds_the_search(self, graph_tx):
        assert find_paths(graph_tx, "A", "D", max_hops=2) == []
        assert len(find_paths(graph_tx, "A", "D", max_hops=3)) == 1

    def test_max_paths_caps_results(self, make_tx):
        tx = make_tx([("T0", "A", "B", 100, BASE), ("T1", "A", "C", 100, BASE),
                      ("T2", "B", "D", 100, BASE + H), ("T3", "C", "D", 100, BASE + H)])
        assert len(find_paths(tx, "A", "D")) == 2
        assert len(find_paths(tx, "A", "D", max_paths=1)) == 1

    def test_unknown_accounts_return_empty_list_not_error(self, graph_tx):
        assert find_paths(graph_tx, "A", "ZZZ") == []
        assert find_paths(graph_tx, "ZZZ", "A") == []

    def test_no_reverse_route(self, graph_tx):
        assert find_paths(graph_tx, "D", "A") == []
