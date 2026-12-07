"""POST /api/simulate + GET /api/simulate/modes (stateless; no DB needed)."""
from tests.api.conftest import *  # noqa: F401,F403 - client fixture


def _post(client, **over):
    body = {"mode": "direct", "total_amount": 250_000, **over}
    r = client.post("/api/simulate", json=body)
    assert r.status_code == 200, r.text
    return r.json()


def test_modes_endpoint_lists_all_paths(client):
    r = client.get("/api/simulate/modes")
    assert r.status_code == 200
    ids = [m["id"] for m in r.json()["modes"]]
    assert ids == ["direct", "layered", "fan_in", "scatter_gather", "tree"]


def test_direct_scores_low_layered_scores_high(client):
    direct = _post(client)
    layered = _post(client, mode="layered", intermediaries=3)
    assert direct["prediction"]["band"] == "Low"
    assert layered["prediction"]["score"] > direct["prediction"]["score"] + 30
    assert {t["transaction_id"] for t in layered["transactions"]}


def test_validation_rejects_bad_params(client):
    assert client.post("/api/simulate", json={"mode": "nope", "total_amount": 1000}).status_code == 422
    assert client.post("/api/simulate", json={"mode": "direct", "total_amount": 10}).status_code == 422
    assert client.post("/api/simulate", json={"mode": "layered", "total_amount": 1000, "delay_hours": 999}).status_code == 422
    assert client.post("/api/simulate", json={"mode": "tree", "total_amount": 1000, "tree_depth": 9}).status_code == 422


def test_tree_mode_returns_branching_path(client):
    r = _post(client, mode="tree", split_count=2, tree_depth=2)
    assert r["params"]["tree_depth"] == 2
    cols = {a["id"]: a["col"] for a in r["accounts"]}
    assert cols["MID-01"] == 1 and cols["MID-06"] == 2 and cols["DEST"] == 3
