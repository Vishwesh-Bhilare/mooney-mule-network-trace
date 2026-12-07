"""Self-attention complaint report: deterministic, explainable, flagged-network only."""
from __future__ import annotations

import pytest

from intelligence.attention_report import REQUIRED_CHECKLIST_KEYS, build_attention_report


def _inputs():
    accounts = [
        {"account_id": "ACC1", "risk": 88.0, "components": {"Sg": 90.0, "Sb": 70.0, "St": 80.0, "Sf": 75.0},
         "factors": ["Re-sent 80% of incoming volume within 12h"], "ev_depth": 4,
         "in_temporal_cycle": False, "in_sum": 5000.0, "out_sum": 4800.0},
        {"account_id": "ACC2", "risk": 64.0, "components": {"Sg": 60.0, "Sb": 40.0, "St": 50.0, "Sf": 25.0},
         "factors": [], "ev_depth": 2, "in_temporal_cycle": True, "in_sum": 4800.0, "out_sum": 4600.0},
        {"account_id": "ACC3", "risk": 40.0, "components": {"Sg": 30.0, "Sb": 10.0, "St": 20.0, "Sf": 0.0},
         "factors": [], "ev_depth": 1, "in_temporal_cycle": False, "in_sum": 1000.0, "out_sum": 900.0},
    ]
    edges = [{"source": "ACC1", "target": "ACC2", "count": 3, "amount": 4800.0, "transaction_ids": ["TX1", "TX2"]},
             {"source": "ACC2", "target": "ACC3", "count": 2, "amount": 4600.0, "transaction_ids": ["TX3"]}]
    network = {"network_id": "NET001", "size": 3, "risk": 80.0, "mean_risk": 64.0,
               "p90_risk": 83.0, "coordination": 75.0, "internal_volume": 9400.0}
    evidence = {"chains": [{"accounts": ["ACC1", "ACC2"], "hops": 2, "transaction_ids": ["TX1"]}], "cycles": []}
    return network, accounts, edges, evidence


def test_report_is_deterministic_and_attention_rows_sum_to_one():
    net, accounts, edges, evidence = _inputs()
    a = build_attention_report(net, accounts, edges, evidence, [], analysis_id="an1")
    b = build_attention_report(net, accounts, edges, evidence, [], analysis_id="an1")
    assert a == b
    for row in a["attention"]["matrix"]:
        assert sum(row) == pytest.approx(1.0, abs=0.01)
    assert a["attention"]["account_ids"] == ["ACC1", "ACC2", "ACC3"]


def test_primary_subject_and_influence_ranking():
    net, accounts, edges, evidence = _inputs()
    r = build_attention_report(net, accounts, edges, evidence, [], analysis_id="an1")
    assert r["primary_subject_account_id"] == "ACC1"
    assert r["accounts"][0]["account_id"] == "ACC1"
    assert r["accounts"][0]["influence_rank"] == 1
    assert r["prediction"]["band"] == "high priority"
    assert "ACC1" in r["summary"]
    assert r["model"]["heads"] >= 1 and r["model"]["trained_on_labelled_complaints"] is False
    assert {c["key"] for c in r["verification_checklist"]} == set(REQUIRED_CHECKLIST_KEYS)


def test_top_pairs_annotate_observed_transfers():
    net, accounts, edges, evidence = _inputs()
    r = build_attention_report(net, accounts, edges, evidence, [], analysis_id="an1")
    observed = [p for p in r["top_attention_pairs"] if p["observed_transfer"]]
    assert observed, "expected at least one attention pair backed by a real transfer"
    pair = next(p for p in observed if p["from_account"] == "ACC1" and p["to_account"] == "ACC2")
    assert pair["observed_transfer"]["count"] == 3
    assert pair["observed_transfer"]["amount"] == 4800.0


def test_empty_network_is_rejected():
    with pytest.raises(ValueError):
        build_attention_report({"network_id": "NET0", "risk": 0}, [], [], {}, [])
