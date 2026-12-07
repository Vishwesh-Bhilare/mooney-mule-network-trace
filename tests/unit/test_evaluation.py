"""intelligence/evaluation/run — account & network metrics vs ground truth."""
from __future__ import annotations

import pandas as pd
import pytest

from intelligence.evaluation.run import account_metrics, network_metrics


def scores_and_labels(spec):
    """spec: {account: (score, is_mule)} preserving insertion order."""
    s = pd.Series({a: v[0] for a, v in spec.items()}, dtype=float)
    y = pd.Series({a: int(v[1]) for a, v in spec.items()}, dtype=int)
    return s, y


class TestAccountMetrics:
    def test_perfect_ranking_scores_perfectly_at_budget(self):
        s, y = scores_and_labels({
            "p1": (0.9, 1), "p2": (0.8, 1), "n1": (0.7, 0), "n2": (0.6, 0),
            "n3": (0.5, 0), "n4": (0.4, 0), "n5": (0.3, 0), "n6": (0.2, 0),
            "n7": (0.1, 0), "n8": (0.05, 0)})
        m = account_metrics(s, y, budget=0.2)  # flagged k=2
        assert m["flagged"] == 2 and m["tp"] == 2 and m["fp"] == 0
        assert m["precision@budget"] == 1.0
        assert m["recall@budget"] == 1.0
        assert m["f1@budget"] == 1.0
        assert m["fpr@budget"] == 0.0
        assert m["pr_auc"] == pytest.approx(1.0)

    def test_imperfect_ranking_counts(self):
        s, y = scores_and_labels({
            "p1": (0.9, 1), "n1": (0.8, 0), "p2": (0.1, 1), "n2": (0.05, 0),
            "n3": (0.04, 0), "n4": (0.03, 0), "n5": (0.02, 0), "n6": (0.01, 0),
            "n7": (0.0, 0), "n8": (0.0, 0)})
        m = account_metrics(s, y, budget=0.2)  # top2 = p1, n1
        assert m["tp"] == 1 and m["fp"] == 1
        assert m["precision@budget"] == pytest.approx(0.5)
        assert m["recall@budget"] == pytest.approx(0.5)
        assert m["f1@budget"] == pytest.approx(0.5)
        assert m["fpr@budget"] == pytest.approx(1 / 8)  # tn = 8 negatives - 1 fp
        assert 0 < m["pr_auc"] < 1

    def test_budget_rounding_and_minimum_flagged(self):
        s, y = scores_and_labels({f"a{i}": (float(100 - i), i == 0) for i in range(100)})
        assert account_metrics(s, y, budget=0.03)["flagged"] == 3
        # tiny populations still flag at least one account
        s2, y2 = scores_and_labels({"a": (1.0, 1), "b": (0.0, 0), "c": (0.0, 0)})
        assert account_metrics(s2, y2, budget=0.03)["flagged"] == 1

    def test_ties_are_broken_by_original_order(self):
        # stable sort: with all-equal scores the first accounts are flagged
        s, y = scores_and_labels({"p1": (0.5, 1), "p2": (0.5, 1),
                                  "n1": (0.5, 0), "n2": (0.5, 0)})
        m = account_metrics(s, y, budget=0.5)
        assert m["tp"] == 2

    def test_labels_missing_from_scores_are_treated_as_negative(self):
        s, _ = scores_and_labels({"a": (0.9, 0), "b": (0.1, 0)})
        y = pd.Series({"a": 1, "extra": 1})  # 'extra' not scored; 'b' unlabelled
        m = account_metrics(s, y, budget=0.5)
        assert m["tp"] == 1
        assert m["flagged"] == 1


class TestNetworkMetrics:
    def test_synthetic_ground_truth_format(self):
        gt = {"a": {"ring_id": "R1", "pattern": "layering"},
              "b": {"ring_id": "R1", "pattern": "layering"},
              "c": {"ring_id": "R2", "pattern": "cycle"}}
        nets = [{"members": ["a", "b", "x"], "size": 3, "network_id": "NET001"}]
        m = network_metrics(nets, gt)
        assert m["n_networks"] == 1
        assert m["network_recall@50%coverage"] == pytest.approx(0.5)  # only R1 covered
        assert m["per_ring"]["R1"] == {"best_jaccard": pytest.approx(0.667, abs=1e-3),
                                       "coverage": 1.0, "network": "NET001"}
        assert m["per_ring"]["R2"]["coverage"] == 0.0
        assert m["mean_network_purity"] == pytest.approx(2 / 3)

    def test_multi_ring_ground_truth_format(self):
        # AMLSim adapter shape: an account may belong to several rings.
        gt = {"a": {"ring_ids": ["R1", "R2"], "ring_id": "R1", "pattern": "x"},
              "b": {"ring_ids": ["R1"], "ring_id": "R1", "pattern": "x"},
              "c": {"ring_ids": ["R2"], "ring_id": "R2", "pattern": "y"}}
        nets = [{"members": ["a", "b"], "size": 2, "network_id": "NET001"},
                {"members": ["c"], "size": 1, "network_id": "NET002"}]
        m = network_metrics(nets, gt)
        # R1={a,b} fully inside NET001; R2={a,c} is split (a in NET001, c in NET002)
        # but the best network still covers 50% (the recall threshold) of it.
        assert m["network_recall@50%coverage"] == pytest.approx(1.0)
        assert m["per_ring"]["R1"]["coverage"] == 1.0
        assert m["per_ring"]["R2"]["coverage"] == pytest.approx(0.5)

    def test_perfect_networks(self):
        gt = {"a": {"ring_id": "R1"}, "b": {"ring_id": "R1"}}
        nets = [{"members": ["a", "b"], "size": 2, "network_id": "NET001"}]
        m = network_metrics(nets, gt)
        assert m["mean_best_jaccard"] == pytest.approx(1.0)
        assert m["mean_network_purity"] == pytest.approx(1.0)

    def test_no_networks_detected(self):
        gt = {"a": {"ring_id": "R1"}, "b": {"ring_id": "R1"}}
        m = network_metrics([], gt)
        assert m["network_recall@50%coverage"] == 0.0
        assert m["mean_network_purity"] == 0.0
        assert m["per_ring"]["R1"] == {"best_jaccard": 0, "coverage": 0, "network": None}
