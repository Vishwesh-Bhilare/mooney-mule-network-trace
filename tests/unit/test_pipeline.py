"""intelligence/pipeline.run — end-to-end orchestration on hand-built data."""
from __future__ import annotations

import pandas as pd
import pytest

from intelligence.ingestion.generator import generate
from intelligence.ingestion.loader import normalise
from intelligence.pipeline import run as run_pipeline


class TestPipelineOnRing:
    @pytest.fixture(scope="class")
    @classmethod
    def res(cls, ring_tx):
        return run_pipeline(ring_tx)

    @pytest.fixture(scope="class")
    @classmethod
    def tx(cls, ring_tx):
        return ring_tx

    def test_returns_all_expected_keys(self, res):
        for key in ["graph", "scores", "networks", "ev_path", "ev_cycle",
                    "ev_depth", "communities", "explain"]:
            assert key in res

    def test_scores_cover_every_account_with_bounded_signals(self, res, tx):
        df = res["scores"]
        accounts = set(tx["source_account"]) | set(tx["destination_account"])
        assert set(df.index) == accounts
        for col in ["Sg", "Sb", "St", "Sf", "R"]:
            assert df[col].between(0, 100).all(), col

    def test_risk_equals_weighted_fusion_of_signals(self, res):
        df = res["scores"]
        expected = 0.30 * df["Sg"] + 0.25 * df["Sb"] + 0.25 * df["St"] + 0.20 * df["Sf"]
        expected.name = "R"
        pd.testing.assert_series_equal(df["R"], expected, check_exact=False)

    def test_chain_accounts_get_depth_and_sf(self, res):
        # A..E sit on 4-hop chains -> Sf = 25*(4-1) = 75; fillers never chain.
        for acct in ["A", "B", "C", "D", "E"]:
            assert res["ev_depth"][acct] == 4
            assert res["scores"].loc[acct, "Sf"] == pytest.approx(75.0)
        assert res["scores"].loc["F0", "Sf"] == 0.0

    def test_passthrough_signal_for_forwarding_accounts(self, res):
        # B, C, D each receive 3 transfers and forward ~all of it within an hour.
        for acct in ["B", "C", "D"]:
            assert res["scores"].loc[acct, "St"] == pytest.approx(100.0)
        assert res["scores"].loc["A", "St"] == 0.0  # A receives nothing

    def test_evidence_path_is_the_observed_chain_in_order(self, res, tx):
        path_ids = res["ev_path"]["B"]
        by_id = tx.set_index("transaction_id")
        path = by_id.loc[path_ids]
        assert len(path_ids) == res["ev_depth"]["B"] == 4
        assert list(path["source_account"]) == ["A", "B", "C", "D"]
        assert list(path["destination_account"]) == ["B", "C", "D", "E"]
        assert path["t"].is_monotonic_increasing

    def test_graph_aggregates_repeated_transfers(self, res):
        assert res["graph"]["A"]["B"]["count"] == 3
        assert res["graph"]["A"]["B"]["amount"] == pytest.approx(150000.0)

    def test_every_account_has_a_community(self, res):
        assert res["scores"]["community"].notna().all()
        assert res["communities"]

    def test_explain_callable_reports_chain_and_passthrough(self, res):
        factors = res["explain"]("B")
        assert any("forwarding chain of 4 hops" in f for f in factors)
        assert any("Re-sent 100%" in f for f in factors)

    def test_explain_unknown_account_raises_key_error(self, res):
        with pytest.raises(KeyError):
            res["explain"]("NOPE")

    def test_networks_sorted_by_risk_desc_with_sequential_ids(self, res):
        risks = [n["risk"] for n in res["networks"]]
        assert risks == sorted(risks, reverse=True)
        assert [n["network_id"] for n in res["networks"]] == \
            [f"NET{i + 1:03d}" for i in range(len(res["networks"]))]

    def test_deterministic_across_runs(self, ring_tx):
        r1 = run_pipeline(ring_tx)
        r2 = run_pipeline(ring_tx)
        pd.testing.assert_series_equal(r1["scores"]["R"], r2["scores"]["R"])
        assert [n["members"] for n in r1["networks"]] == [n["members"] for n in r2["networks"]]

    def test_chain_parameters_are_passed_through(self, ring_tx):
        # A minimum amount above every transfer kills all chain evidence.
        res = run_pipeline(ring_tx, chain_kw={"min_amount": 10**9})
        assert res["ev_depth"] == {}
        assert (res["scores"]["Sf"] == 0).all()


class TestPipelineOnGeneratedData:
    """Small generated dataset (fast, seeded): planted mules should surface."""

    @pytest.fixture(scope="class")
    @classmethod
    def generated(cls):
        tx, _acc, gt = generate(seed=3, n_accounts=150, n_layering=1, n_cycle=1)
        clean, _ = normalise(tx)
        return run_pipeline(clean), gt

    def test_detects_at_least_one_network(self, generated):
        res, _gt = generated
        assert len(res["networks"]) >= 1

    def test_top_accounts_are_mostly_planted_mules(self, generated):
        res, gt = generated
        top10 = res["scores"]["R"].sort_values(ascending=False).head(10).index
        planted = sum(a in gt for a in top10)
        assert planted >= 5  # loose bound: ranking quality, not exact membership


class TestPipelineInvariantsOnGenerated:
    def test_no_nan_risk_scores(self, ring_tx):
        res = run_pipeline(ring_tx)
        assert not res["scores"][["Sg", "Sb", "St", "Sf", "R"]].isna().any().any()
