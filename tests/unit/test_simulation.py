"""Fund-flow simulator: generated paths must behave like the patterns they claim
to be, and the graph-intelligence score must move the way the live detectors do.
"""
from intelligence.simulation.simulator import build_transactions, run_simulation

BASE = {"mode": "direct", "total_amount": 250_000, "retention_pct": 2.0, "delay_hours": 1.0, "repeats": 1}


def sim(**over):
    return run_simulation({**BASE, **over})


def test_direct_is_a_single_low_risk_hop():
    r = sim()
    assert len(r["transactions"]) == 1
    tx = r["transactions"][0]
    assert (tx["source"], tx["destination"], tx["amount"]) == ("SRC-01", "DEST", 250_000.0)
    assert r["prediction"]["score"] < 30
    assert r["prediction"]["band"] == "Low"
    assert r["metrics"]["delivered_to_destination"] == 250_000.0


def test_layered_chain_scores_far_above_direct_and_conserves_funds():
    r = sim(mode="layered", intermediaries=3)
    direct = sim()
    assert r["prediction"]["score"] >= 50
    assert r["prediction"]["score"] > direct["prediction"]["score"] + 30
    assert r["metrics"]["longest_chain_hops"] == 4  # SRC->MID->MID->MID->DEST, linked within 6h
    # Each of the 3 intermediaries keeps 2% before forwarding.
    assert abs(r["metrics"]["delivered_to_destination"] - 250_000 * 0.98**3) < 1.0
    kept = r["metrics"]["retained_by_intermediaries"]
    assert abs(kept - (250_000 - r["metrics"]["delivered_to_destination"])) < 0.01
    mids = [a for a in r["accounts"] if a["role"] == "intermediary"]
    assert len(mids) == 3 and all(a["inflow"] > a["outflow"] > 0 for a in mids)


def test_slowing_the_path_breaks_chain_detection():
    fast = sim(mode="layered", intermediaries=3, delay_hours=1)
    slow = sim(mode="layered", intermediaries=3, delay_hours=24)
    # 24h >> the 6h chain window and the 12h pass-through window.
    assert slow["metrics"]["longest_chain_hops"] == 1
    assert slow["metrics"]["longest_static_path_hops"] == 4  # structure is unchanged
    assert slow["prediction"]["score"] < fast["prediction"]["score"] - 20
    assert any("separate, unrelated transfers" in f for f in slow["prediction"]["factors"])


def test_fan_in_gathers_then_forwards():
    total = 240_000
    r = sim(mode="fan_in", source_count=4, total_amount=total)
    sources = [a for a in r["accounts"] if a["role"] == "source"]
    collector = next(a for a in r["accounts"] if a["role"] == "collector")
    assert len(sources) == 4
    assert sum(a["initial_balance"] for a in sources) == total
    assert collector["indeg"] == 4
    assert abs(r["metrics"]["delivered_to_destination"] - total * 0.98) < 1.0
    # The forwarded lump is bigger than any single incoming chunk, so chain
    # linking misses it — but pass-through (St rule) still fires at full weight.
    assert r["prediction"]["components"]["passthrough"]["score"] == 100.0
    assert r["prediction"]["score"] >= 50


def test_scatter_gather_splits_and_recombines():
    r = sim(mode="scatter_gather", split_count=4)
    origin = next(a for a in r["accounts"] if a["role"] == "origin")
    mids = [a for a in r["accounts"] if a["role"] == "intermediary"]
    assert origin["outdeg"] == 4 and len(mids) == 4
    chunks = {t["destination"]: t["amount"] for t in r["transactions"] if t["source"] == "SRC-01"}
    assert len(set(chunks.values())) == 1  # equal splits
    assert abs(sum(chunks.values()) - 250_000) < 0.01
    assert r["prediction"]["score"] > sim()["prediction"]["score"] + 20


def test_repeats_build_pass_through_evidence():
    once = sim(mode="layered", intermediaries=3, repeats=1)
    thrice = sim(mode="layered", intermediaries=3, repeats=3)
    # St needs 3+ forwarded transfers to reach full weight (live TAMR rule).
    assert thrice["metrics"]["transfers"] == 3 * once["metrics"]["transfers"]
    assert thrice["prediction"]["components"]["passthrough"]["score"] > \
        once["prediction"]["components"]["passthrough"]["score"]
    assert thrice["prediction"]["score"] > once["prediction"]["score"]


def test_generated_transactions_are_valid_and_time_ordered():
    for mode, kw in [("direct", {}), ("layered", {"intermediaries": 5}),
                     ("fan_in", {"source_count": 6}), ("scatter_gather", {"split_count": 3})]:
        tx = build_transactions(mode, 123_456, retention_pct=5, delay_hours=2, repeats=2, **kw)
        assert (tx["amount"] > 0).all()
        assert (tx["source_account"] != tx["destination_account"]).all()
        assert tx["transaction_id"].is_unique
        assert tx["timestamp"].is_monotonic_increasing


def test_branching_tree_spreads_then_recombines():
    # Not a straight line: origin fans out, each branch fans out again, leaves recombine.
    r = sim(mode="tree", split_count=2, tree_depth=2, total_amount=250_000)
    by_col = {}
    for a in r["accounts"]:
        by_col.setdefault(a["col"], []).append(a["id"])
    assert by_col[0] == ["SRC-01"]
    assert by_col[1] == ["MID-01", "MID-02"]
    assert by_col[2] == ["MID-03", "MID-04", "MID-05", "MID-06"]
    assert by_col[3] == ["DEST"]
    edges = {(e["source"], e["target"]) for e in r["edges"]}
    assert ("SRC-01", "MID-01") in edges and ("MID-01", "MID-03") in edges and ("MID-06", "DEST") in edges
    # Each root-to-destination path retains 2% at each of the 2 intermediary levels.
    assert abs(r["metrics"]["delivered_to_destination"] - 250_000 * 0.98**2) < 1.0
    assert r["metrics"]["intermediaries"] == 6
    assert r["prediction"]["score"] > sim()["prediction"]["score"] + 20
    assert any("branch out like a tree" in f for f in r["prediction"]["factors"])


def test_tree_depth_is_capped_to_drawable_size():
    r = sim(mode="tree", split_count=3, tree_depth=3)
    assert r["params"]["tree_depth"] == 2  # 3^3 = 27 leaves would be unreadable; capped to 9
    assert r["metrics"]["intermediaries"] == 12  # 3 + 9


def test_amount_slider_scales_every_hop():
    small = sim(mode="layered", intermediaries=2, total_amount=50_000)
    big = sim(mode="layered", intermediaries=2, total_amount=500_000)
    assert small["transactions"][0]["amount"] == 50_000.0
    assert big["transactions"][0]["amount"] == 500_000.0
    assert big["metrics"]["delivered_to_destination"] > small["metrics"]["delivered_to_destination"] * 9
