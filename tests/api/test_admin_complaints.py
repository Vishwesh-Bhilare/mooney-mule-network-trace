"""Admin queue + whole-network hold + attention complaint workflow.

draft (generated) -> verified (admin cross-checks the full checklist) ->
filed (complaint reference recorded, accounts marked complaint_filed).
"""
from __future__ import annotations

import pytest

from backend.app.models.tables import Evidence, NetworkAlert, NetworkMember
from intelligence.attention_report import REQUIRED_CHECKLIST_KEYS


@pytest.fixture()
def seeded_network(db_session):
    alert = NetworkAlert(analysis_id="an1", network_id="NET001", size=2, risk=80.0,
                         mean_risk=64.0, p90_risk=83.2, coordination=75.0, internal_volume=1500.0)
    low = NetworkAlert(analysis_id="an1", network_id="NET002", size=1, risk=30.0,
                       mean_risk=30.0, p90_risk=30.0, coordination=0.0, internal_volume=0.0)
    db_session.add_all([alert, low])
    db_session.flush()
    db_session.add_all([
        NetworkMember(network_alert_id=alert.id, account_id="ACC1", risk=88.0),
        NetworkMember(network_alert_id=alert.id, account_id="ACC2", risk=40.0),
        NetworkMember(network_alert_id=low.id, account_id="ACC3", risk=30.0),
        Evidence(analysis_id="an1", account_id="ACC1", evidence_type="chain", tx_ids=["TX1", "TX2"]),
    ])
    db_session.commit()
    return alert


def _full_checklist():
    return {k: True for k in REQUIRED_CHECKLIST_KEYS}


class TestAdminQueue:
    def test_queue_requires_admin(self, client, seeded_network):
        assert client.get("/api/admin/queue", params={"analysis_id": "an1"}).status_code == 401

    def test_queue_lists_only_flagged_networks_above_min_risk(self, client, admin_headers, seeded_network):
        rows = client.get("/api/admin/queue", params={"analysis_id": "an1"},
                          headers=admin_headers).json()
        assert [r["network_id"] for r in rows] == ["NET001"]  # NET002 (risk 30) is below the default 50
        row = rows[0]
        assert row["primary_subject_account_id"] == "ACC1"
        assert row["internal_transfers"] == 2  # TX1 + TX2 inside; TX3 from ACC3 is outside
        assert {a["account_id"] for a in row["accounts"]} == {"ACC1", "ACC2"}

        rows = client.get("/api/admin/queue", params={"analysis_id": "an1", "min_risk": 0},
                          headers=admin_headers).json()
        assert {r["network_id"] for r in rows} == {"NET001", "NET002"}

    def test_queue_unknown_analysis_is_404(self, client, admin_headers):
        assert client.get("/api/admin/queue", params={"analysis_id": "nope"},
                          headers=admin_headers).status_code == 404


class TestNetworkHold:
    def test_hold_and_release_whole_network(self, client, admin_headers, seeded_network):
        r = client.post("/api/admin/networks/NET001/hold",
                        json={"analysis_id": "an1", "reason": "suspected mule network"},
                        headers=admin_headers)
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["accounts_updated"] == 2
        assert {c["account_id"] for c in body["controls"]} == {"ACC1", "ACC2"}
        assert all(c["status"] == "held" for c in body["controls"])

        r = client.post("/api/admin/networks/NET001/release",
                        json={"analysis_id": "an1", "reason": "cleared on review"},
                        headers=admin_headers)
        assert r.status_code == 200
        assert {c["status"] for c in r.json()["controls"]} == {"released"}

    def test_network_hold_requires_admin_and_known_network(self, client, seeded_network):
        assert client.post("/api/admin/networks/NET001/hold",
                           json={"analysis_id": "an1"}).status_code == 401
        r = client.post("/api/admin/networks/NET99/hold", json={"analysis_id": "an1"},
                        headers={"Authorization": "Bearer x"})
        assert r.status_code == 401  # auth is checked before the network lookup


class TestComplaintWorkflow:
    def _generate(self, client, admin_headers):
        r = client.post("/api/admin/networks/NET001/attention-report",
                        json={"analysis_id": "an1"}, headers=admin_headers)
        assert r.status_code == 201, r.text
        return r.json()

    def test_generate_requires_admin(self, client, seeded_network):
        r = client.post("/api/admin/networks/NET001/attention-report", json={"analysis_id": "an1"})
        assert r.status_code == 401

    def test_generate_creates_draft_from_model_prediction(self, client, admin_headers, seeded_network):
        c = self._generate(client, admin_headers)
        assert c["status"] == "draft"
        assert c["network_id"] == "NET001"
        assert c["primary_subject_account_id"] == "ACC1"
        report = c["report"]
        assert report["prediction"]["risk"] == 80.0
        assert report["primary_subject_account_id"] == "ACC1"
        assert {a["account_id"] for a in report["accounts"]} == {"ACC1", "ACC2"}
        assert report["evidence"]["chains"][0]["transaction_ids"] == ["TX1", "TX2"]
        assert "# Cyber-crime complaint (draft)" in c["report_markdown"]

        latest = client.get("/api/admin/networks/NET001/complaint", params={"analysis_id": "an1"},
                            headers=admin_headers).json()
        assert latest["id"] == c["id"]

    def test_generate_unknown_network_is_404(self, client, admin_headers, seeded_network):
        r = client.post("/api/admin/networks/NET99/attention-report",
                        json={"analysis_id": "an1"}, headers=admin_headers)
        assert r.status_code == 404

    def test_verify_requires_the_full_checklist(self, client, admin_headers, seeded_network):
        c = self._generate(client, admin_headers)
        r = client.post(f"/api/admin/complaints/{c['id']}/verify",
                        json={"decision": "verified", "checklist": {"amounts_checked": True}},
                        headers=admin_headers)
        assert r.status_code == 422
        still = client.get(f"/api/admin/complaints/{c['id']}", headers=admin_headers).json()
        assert still["status"] == "draft"

    def test_file_before_verify_is_422(self, client, admin_headers, seeded_network):
        c = self._generate(client, admin_headers)
        r = client.post(f"/api/admin/complaints/{c['id']}/file", json={}, headers=admin_headers)
        assert r.status_code == 422

    def test_verify_then_file_marks_accounts_complaint_filed(self, client, admin_headers, seeded_network):
        c = self._generate(client, admin_headers)
        r = client.post(f"/api/admin/complaints/{c['id']}/verify",
                        json={"decision": "verified", "notes": "cross-checked TX1/TX2",
                              "checklist": _full_checklist()},
                        headers=admin_headers)
        assert r.status_code == 200, r.text
        assert r.json()["status"] == "verified"
        assert r.json()["verified_by"] == "admin"

        r = client.post(f"/api/admin/complaints/{c['id']}/file", json={}, headers=admin_headers)
        assert r.status_code == 200, r.text
        filed = r.json()
        assert filed["status"] == "filed"
        assert filed["complaint_ref"].startswith("CC-")
        assert filed["filed_by"] == "admin"

        controls = {row["account_id"]: row["status"] for row in
                    client.get("/api/admin/controls", params={"analysis_id": "an1"}).json()}
        assert controls == {"ACC1": "complaint_filed", "ACC2": "complaint_filed"}

        md = client.get(f"/api/admin/complaints/{c['id']}/report", params={"format": "md"},
                        headers=admin_headers)
        assert md.status_code == 200 and filed["complaint_ref"] in md.text

    def test_rejected_report_cannot_be_filed(self, client, admin_headers, seeded_network):
        c = self._generate(client, admin_headers)
        r = client.post(f"/api/admin/complaints/{c['id']}/verify",
                        json={"decision": "rejected", "notes": "legitimate payroll pattern"},
                        headers=admin_headers)
        assert r.status_code == 200 and r.json()["status"] == "rejected"
        r = client.post(f"/api/admin/complaints/{c['id']}/file", json={}, headers=admin_headers)
        assert r.status_code == 422

    def test_unknown_complaint_is_404(self, client, admin_headers):
        assert client.get("/api/admin/complaints/nope", headers=admin_headers).status_code == 404
