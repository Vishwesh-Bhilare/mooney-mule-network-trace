"""GET /api/evaluation: read-only view of experiments/results*.json."""
from __future__ import annotations

import json

import pytest

from backend.app.api import evaluation as ev

M = {"pr_auc": 0.9, "precision@budget": 0.8, "recall@budget": 0.7, "f1@budget": 0.75,
     "fpr@budget": 0.01, "flagged": 10, "tp": 8, "fp": 2}
RESULTS = {
    "data": "SYNTHETIC (generated; not real bank data)", "n_accounts": 100, "n_planted_mules": 11,
    "alert_budget": 0.1, "pipeline_seconds": 1.5,
    "account_level": {"E4 TRACE hybrid (TAMR)": M},
    "network_level": {"network_recall@50%coverage": 1.0, "mean_best_jaccard": 0.8, "n_networks": 1,
                      "mean_network_purity": 0.9,
                      "per_ring": {"R1": {"best_jaccard": 0.8, "coverage": 1.0, "network": "NET001"}}},
}


@pytest.fixture()
def exp(tmp_path, monkeypatch):
    monkeypatch.setattr(ev, "EXPERIMENTS_DIR", tmp_path)
    return tmp_path


def put(d, name, data):
    (d / name).write_text(data if isinstance(data, str) else json.dumps(data))


def test_missing_directory_lists_nothing(client, tmp_path, monkeypatch):
    monkeypatch.setattr(ev, "EXPERIMENTS_DIR", tmp_path / "nope")
    assert client.get("/api/evaluation").json() == {"runs": []}


def test_lists_only_valid_results_files(client, exp):
    put(exp, "results.json", RESULTS)
    put(exp, "results_amlsim.json", RESULTS)
    put(exp, "notes.json", RESULTS)             # not results*.json
    put(exp, "results_bad.json", "not json")    # unreadable
    put(exp, "results_empty.json", {"x": 1})    # no account_level
    runs = client.get("/api/evaluation").json()["runs"]
    assert [r["name"] for r in runs] == ["results.json", "results_amlsim.json"]
    assert [r["label"] for r in runs] == ["Default run", "AMLSim run"]
    assert runs[0]["data"].startswith("SYNTHETIC")


def test_run_returns_results_verbatim_with_synthetic_caveats(client, exp):
    put(exp, "results.json", RESULTS)
    body = client.get("/api/evaluation/results.json").json()
    assert body["results"] == RESULTS
    assert any("synthetic" in c.lower() for c in body["caveats"])
    assert any("labels" in c.lower() for c in body["caveats"])


def test_amlsim_run_gets_amlsim_caveats(client, exp):
    put(exp, "results_amlsim.json", RESULTS)
    caveats = client.get("/api/evaluation/results_amlsim.json").json()["caveats"]
    assert any("simulation steps" in c for c in caveats)
    assert not any("generator and the detector share" in c for c in caveats)


def test_nan_values_are_served_as_null(client, exp):
    put(exp, "results.json", '{"account_level": {"m": {"pr_auc": NaN, "tp": 1}}}')
    body = client.get("/api/evaluation/results.json").json()
    assert body["results"]["account_level"]["m"] == {"pr_auc": None, "tp": 1}


@pytest.mark.parametrize("name", ["secret.json", "results..json", "results.json.bak", "results_missing.json"])
def test_unknown_or_invalid_names_are_404(client, exp, name):
    put(exp, "secret.json", RESULTS)
    assert client.get(f"/api/evaluation/{name}").status_code == 404


def test_unreadable_run_is_500(client, exp):
    put(exp, "results.json", "not json")
    assert client.get("/api/evaluation/results.json").status_code == 500
