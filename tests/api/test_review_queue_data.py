"""Data behind the redesign: overview network enrichment (internal transfers,
active days), network-detail transfer list, account network membership."""
from __future__ import annotations

import pandas as pd

import backend.app.main as main_module
from backend.app.models.tables import NetworkAlert, NetworkMember
from intelligence.ingestion.loader import normalise

from tests.conftest import BASE, H


def test_overview_networks_carry_internal_activity(client, db_session):
    alert = NetworkAlert(analysis_id="an1", network_id="NET001", size=2, risk=80.0,
                         mean_risk=64.0, p90_risk=80.0, coordination=75.0,
                         internal_volume=1500.0)
    db_session.add(alert)
    db_session.flush()
    db_session.add_all([
        NetworkMember(network_alert_id=alert.id, account_id="ACC1", risk=88.0),
        NetworkMember(network_alert_id=alert.id, account_id="ACC2", risk=40.0),
    ])
    db_session.commit()

    r = client.get("/api/overview", params={"analysis_id": "an1"})
    assert r.status_code == 200, r.text
    net = r.json()["top_networks"][0]
    assert net["network_id"] == "NET001"
    assert net["internal_volume"] == 1500.0
    # TX1 ACC1->ACC2 and TX2 ACC2->ACC1 are internal; TX3 (ACC3->ACC1) is not
    assert net["internal_transfers"] == 2
    assert net["active_days"] == [{"date": "2026-01-01", "count": 2}]


def _seed_analysis(client):
    tx, _ = normalise(pd.DataFrame([
        {"transaction_id": "T1", "source_account": "A", "destination_account": "B",
         "amount": 10000, "timestamp": BASE},
        {"transaction_id": "T2", "source_account": "B", "destination_account": "C",
         "amount": 9000, "timestamp": BASE + H},
        {"transaction_id": "T3", "source_account": "C", "destination_account": "A",
         "amount": 8000, "timestamp": BASE + 2 * H},
        {"transaction_id": "T4", "source_account": "A", "destination_account": "D",
         "amount": 5000, "timestamp": BASE + 3 * H},
    ]))
    scores = pd.DataFrame(
        {"Sg": [90.0, 80.0, 70.0, 10.0], "Sb": [50.0] * 4, "St": [50.0] * 4, "Sf": [50.0] * 4,
         "c_Sg": [27.0, 24.0, 21.0, 3.0], "c_Sb": [12.5] * 4, "c_St": [12.5] * 4, "c_Sf": [10.0] * 4,
         "R": [62.0, 59.0, 56.0, 28.0], "community": [0, 0, 0, 1]},
        index=["A", "B", "C", "D"])
    res = {"scores": scores, "ev_path": {}, "ev_cycle": {},
           "explain": lambda a: [],
           "networks": [{"network_id": "NET001", "members": ["A", "B", "C"], "size": 3,
                         "risk": 59.0, "mean_risk": 59.0, "p90_risk": 61.4,
                         "coordination": 66.0, "internal_volume": 27000.0}]}
    main_module.ANALYSES["testan"] = {"status": "done", "dataset_id": "dsX", "res": res, "tx": tx}
    return res


def test_network_detail_lists_internal_transfers_in_time_order(client):
    _seed_analysis(client)
    try:
        r = client.get("/api/networks/NET001", params={"analysis_id": "testan"})
        assert r.status_code == 200, r.text
        body = r.json()
        assert [t["transaction_id"] for t in body["transfers"]] == ["T1", "T2", "T3"]  # T4 leaves the network
        assert body["transfers"][0]["source"] == "A"
        assert body["transfers"][0]["amount"] == 10000.0
    finally:
        main_module.ANALYSES.pop("testan", None)


def test_account_card_carries_network_membership(client):
    _seed_analysis(client)
    try:
        a = client.get("/api/accounts/A", params={"analysis_id": "testan"}).json()
        d = client.get("/api/accounts/D", params={"analysis_id": "testan"}).json()
        assert a["network_id"] == "NET001"
        assert d["network_id"] is None
        # TAMR weights come from the backend (single source of truth), not the UI
        assert a["weights"] == {"Sg": 0.3, "Sb": 0.25, "St": 0.25, "Sf": 0.2}
    finally:
        main_module.ANALYSES.pop("testan", None)
