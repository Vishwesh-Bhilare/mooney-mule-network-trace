"""Route tracker API: graph for selection + track a clicked route.

Seeds main.ANALYSES directly (in-memory, like an upload+run in the same
process) so the test stays off PostgreSQL/Neo4j entirely.
"""
import pandas as pd
import pytest

import backend.app.main as main
from intelligence.pipeline import run as run_pipeline
from tests.conftest import BASE, H, build_tx


@pytest.fixture()
def seeded(client):
    rows, n = [], 0

    def add(s, d, a, ts):
        nonlocal n
        rows.append((f"TX{n:03d}", s, d, a, ts))
        n += 1

    for k in range(3):  # ring A->B->C->D->E, 1h dwell, slight skim per hop
        off = pd.Timedelta(minutes=10 * k)
        add("A", "B", 50000, BASE + off)
        add("B", "C", 49000, BASE + H + off)
        add("C", "D", 48000, BASE + 2 * H + off)
        add("D", "E", 47000, BASE + 3 * H + off)
    tx = build_tx(rows)
    res = run_pipeline(tx)
    aid = "an-route-test"
    main.ANALYSES[aid] = {"status": "done", "dataset_id": "ds-route-test", "res": res, "tx": tx}
    main.DATASETS["ds-route-test"] = {"tx": tx, "report": {}}
    yield client, aid
    main.ANALYSES.pop(aid, None)
    main.DATASETS.pop("ds-route-test", None)


def test_route_graph_lists_accounts_and_edges(seeded):
    client, aid = seeded
    r = client.get(f"/api/route/graph?analysis_id={aid}")
    assert r.status_code == 200, r.text
    g = r.json()
    assert {n["account_id"] for n in g["nodes"]} == {"A", "B", "C", "D", "E"}
    edges = {(e["source"], e["target"]) for e in g["edges"]}
    assert ("A", "B") in edges and ("D", "E") in edges
    assert all("risk" in n and "components" in n for n in g["nodes"])


def test_track_explicit_route_scores_mule_pattern(seeded):
    client, aid = seeded
    r = client.post("/api/route/track", json={"analysis_id": aid, "path": ["A", "B", "C", "D", "E"]})
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["resolved_path"] == ["A", "B", "C", "D", "E"]
    assert out["prediction"]["score"] >= 50
    assert [a["account_id"] for a in out["accounts"] if "intermediary" in a["role"]] == ["B", "C", "D"]
    assert all(h["observed"] and h["count"] == 3 for h in out["hops"])


def test_track_direct_route_scores_low(seeded):
    client, aid = seeded
    r = client.post("/api/route/track", json={"analysis_id": aid, "path": ["A", "B"]})
    assert r.status_code == 200, r.text
    assert r.json()["prediction"]["band"] == "Low"


def test_track_endpoints_and_validation(seeded):
    client, aid = seeded
    r = client.post("/api/route/track", json={"analysis_id": aid, "source": "A", "destination": "E"})
    assert r.status_code == 200, r.text
    assert r.json()["resolved_path"] == ["A", "B", "C", "D", "E"]
    assert client.post("/api/route/track", json={"analysis_id": aid, "path": ["A", "NOPE"]}).status_code == 422
    assert client.post("/api/route/track", json={"analysis_id": aid}).status_code == 422
    assert client.get("/api/route/graph?analysis_id=nope").status_code == 404
