"""Case report network range: first/last internal transfer timestamps.

Regression: the case Summary previously derived its date range from the
evidence timeline only (9 Jan–9 Jan) instead of all internal transfers
(5–10 Jan for the demo case).
"""
from __future__ import annotations

from backend.app.models.tables import Investigation, NetworkAlert, NetworkMember


def test_report_network_carries_internal_transfer_range(client, db_session):
    alert = NetworkAlert(analysis_id="an1", network_id="NET001", size=2, risk=80.0,
                         mean_risk=64.0, p90_risk=80.0, coordination=75.0,
                         internal_volume=1500.0)
    db_session.add(alert)
    db_session.flush()
    db_session.add_all([
        NetworkMember(network_alert_id=alert.id, account_id="ACC1", risk=88.0),
        NetworkMember(network_alert_id=alert.id, account_id="ACC2", risk=40.0),
    ])
    case = Investigation(analysis_id="an1", network_alert_id=alert.id, title="Review NET001")
    db_session.add(case)
    db_session.commit()

    r = client.get(f"/api/cases/{case.id}/report")
    assert r.status_code == 200, r.text
    net = r.json()["network"]
    # Internal transfers are TX1 (09:00) and TX2 (10:00); TX3 involves ACC3 (not a member)
    assert net["first_tx"].startswith("2026-01-01T09:00")
    assert net["last_tx"].startswith("2026-01-01T10:00")
