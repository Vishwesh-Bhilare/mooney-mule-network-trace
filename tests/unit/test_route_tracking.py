"""Route tracker: select a path on the account graph, model tracks it down.

Fixture data is the shared ring A->B->C->D->E (3 passes, ~1h dwell each),
extended here with a funder (Z->A) and a cash-out step (E->CASH) so upstream /
downstream expansion has something to find.
"""
import pandas as pd
import pytest

from intelligence.pipeline import run as run_pipeline
from intelligence.route_tracking import track_route
from tests.conftest import BASE, H, build_tx


@pytest.fixture(scope="module")
def tracked(ring_tx):
    extra = build_tx([
        ("TXZ01", "Z", "A", 60000, BASE - pd.Timedelta(hours=2)),
        ("TXC01", "E", "CASH", 46000, BASE + 4 * H),
    ])
    tx = build_tx(list(ring_tx[["transaction_id", "source_account", "destination_account",
                                "amount", "timestamp"]].itertuples(index=False, name=None))
                  + list(extra[["transaction_id", "source_account", "destination_account",
                                "amount", "timestamp"]].itertuples(index=False, name=None)))
    return tx, run_pipeline(tx)["scores"]


def test_explicit_mule_route_scores_high(tracked):
    tx, scores = tracked
    r = track_route(tx, scores, path=["A", "B", "C", "D", "E"])
    assert r["resolved_path"] == ["A", "B", "C", "D", "E"]
    assert r["prediction"]["score"] >= 50
    assert r["prediction"]["band"] in ("Needs review", "High priority")
    mids = [a for a in r["accounts"] if "intermediary" in a["role"]]
    assert [m["account_id"] for m in mids] == ["B", "C", "D"]
    # Each intermediary forwards ~98% of its route inflow within an hour.
    assert all(m["route_out"] > 0.9 * m["route_in"] for m in mids)
    assert r["metrics"]["longest_chain_hops"] >= 3
    assert r["metrics"]["temporal_path_found"] is True


def test_direct_route_without_intermediaries_scores_low(tracked):
    tx, scores = tracked
    r = track_route(tx, scores, path=["A", "B"])
    assert r["metrics"]["intermediaries"] == 0
    assert r["prediction"]["components"]["intermediary_risk"]["score"] == 0.0
    assert r["prediction"]["score"] < 35
    assert r["prediction"]["band"] == "Low"


def test_endpoints_mode_finds_the_time_ordered_path(tracked):
    tx, scores = tracked
    r = track_route(tx, scores, source="A", destination="E")
    assert r["mode"] == "endpoints"
    assert r["resolved_path"] == ["A", "B", "C", "D", "E"]
    assert "actual transfers" in r["resolution"]


def test_gap_in_explicit_route_is_bridged_through_observed_transfers(tracked):
    tx, scores = tracked
    r = track_route(tx, scores, path=["A", "E"])
    assert r["resolved_path"] == ["A", "B", "C", "D", "E"]
    assert r["bridged_segments"] and r["bridged_segments"][0]["via"] == ["B", "C", "D"]
    assert r["missing_hops"] == []


def test_unbridgeable_hop_is_reported_not_invented(tracked):
    tx, scores = tracked
    r = track_route(tx, scores, path=["A", "Z"])  # funds flow Z->A, never A->Z
    assert r["missing_hops"] == [["A", "Z"]]
    assert r["hops"][0]["observed"] is False
    assert any("No observed transfers A → Z" in f for f in r["prediction"]["factors"])


def test_upstream_and_downstream_expansion(tracked):
    tx, scores = tracked
    r = track_route(tx, scores, path=["B", "C", "D"])
    assert [u["account_id"] for u in r["upstream"]] == ["A", "Z"]  # funder, then funder's funder
    assert [d["account_id"] for d in r["downstream"]] == ["E", "CASH"]
    assert r["upstream"][0]["amount"] == 150000.0  # 3 passes of 50,000 into B via A


def test_unknown_and_unreachable_routes_raise(tracked):
    tx, scores = tracked
    with pytest.raises(ValueError, match="Unknown account"):
        track_route(tx, scores, path=["A", "NOPE"])
    with pytest.raises(ValueError, match="No observed path"):
        track_route(tx, scores, source="E", destination="Z")
    with pytest.raises(ValueError):
        track_route(tx, scores, path=["A"])
