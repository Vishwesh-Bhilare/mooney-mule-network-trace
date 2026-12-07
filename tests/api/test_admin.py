"""Admin login + account/transaction controls + account transaction history."""
from __future__ import annotations

import time

import pytest

from backend.app.core import security


class TestAdminLogin:
    def test_wrong_password_is_401(self, client):
        r = client.post("/api/admin/login", json={"username": "admin", "password": "nope"})
        assert r.status_code == 401

    def test_correct_credentials_issue_a_working_token(self, client, admin_headers):
        r = client.get("/api/admin/me", headers=admin_headers)
        assert r.status_code == 200
        assert r.json() == {"username": "admin", "admin": True}

    def test_no_default_password_when_env_unset(self, client, monkeypatch):
        # Regression: there must be no built-in fallback password. With
        # ADMIN_PASSWORD/ADMIN_SECRET unset, every login fails and even a
        # token forged with an empty signing key does not verify.
        monkeypatch.delenv("ADMIN_PASSWORD", raising=False)
        monkeypatch.delenv("ADMIN_SECRET", raising=False)
        assert security.check_credentials("admin123", "12345678") is False
        assert security.check_credentials("admin", "admin123") is False
        r = client.post("/api/admin/login", json={"username": "admin123", "password": "12345678"})
        assert r.status_code == 401

        import base64, hashlib, hmac, json
        payload = base64.urlsafe_b64encode(json.dumps(
            {"sub": "admin123", "exp": int(time.time()) + 3600}).encode()).rstrip(b"=").decode()
        sig = hmac.new(b"", payload.encode(), hashlib.sha256).hexdigest()
        r = client.get("/api/admin/me", headers={"Authorization": f"Bearer {payload}.{sig}"})
        assert r.status_code == 401

    def test_me_without_token_is_401(self, client):
        assert client.get("/api/admin/me").status_code == 401

    def test_tampered_token_is_401(self, client, admin_headers):
        bad = admin_headers["Authorization"][:-2] + "xx"
        assert client.get("/api/admin/me", headers={"Authorization": bad}).status_code == 401

    def test_expired_token_is_401(self, client, monkeypatch):
        import base64, hashlib, hmac, json
        payload = base64.urlsafe_b64encode(json.dumps(
            {"sub": "admin", "exp": int(time.time()) - 10}).encode()).rstrip(b"=").decode()
        sig = hmac.new(b"test-secret", payload.encode(), hashlib.sha256).hexdigest()
        r = client.get("/api/admin/me", headers={"Authorization": f"Bearer {payload}.{sig}"})
        assert r.status_code == 401


class TestControls:
    def test_mutations_require_admin(self, client):
        r = client.post("/api/admin/accounts/ACC1/hold", json={"analysis_id": "an1"})
        assert r.status_code == 401

    def test_hold_report_release_lifecycle_single_row(self, client, admin_headers):
        r = client.post("/api/admin/accounts/ACC1/hold",
                        json={"analysis_id": "an1", "reason": "reviewing"}, headers=admin_headers)
        assert r.status_code == 200
        assert r.json()["status"] == "held"
        assert r.json()["updated_by"] == "admin"
        assert r.json()["reason"] == "reviewing"

        r = client.post("/api/admin/accounts/ACC1/report-risk",
                        json={"analysis_id": "an1"}, headers=admin_headers)
        assert r.json()["status"] == "risk_reported"

        r = client.post("/api/admin/accounts/ACC1/release",
                        json={"analysis_id": "an1"}, headers=admin_headers)
        assert r.json()["status"] == "released"

        # status listing is public (UI badges) and still one row per account
        rows = client.get("/api/admin/controls", params={"analysis_id": "an1"}).json()
        assert len(rows) == 1 and rows[0]["account_id"] == "ACC1"

    def test_transaction_hold_sits_on_source_account(self, client, admin_headers):
        r = client.post("/api/admin/transactions/TX1/hold",
                        json={"analysis_id": "an1"}, headers=admin_headers)
        assert r.status_code == 200
        body = r.json()
        assert body["account_id"] == "ACC1"       # TX1 is ACC1 -> ACC2
        assert body["transaction_id"] == "TX1"
        assert body["status"] == "held"

    def test_unknown_analysis_account_transaction_are_404(self, client, admin_headers):
        assert client.post("/api/admin/accounts/ACC1/hold",
                           json={"analysis_id": "nope"}, headers=admin_headers).status_code == 404
        assert client.post("/api/admin/accounts/ACC99/hold",
                           json={"analysis_id": "an1"}, headers=admin_headers).status_code == 404
        assert client.post("/api/admin/transactions/TX99/hold",
                           json={"analysis_id": "an1"}, headers=admin_headers).status_code == 404

    def test_controls_for_unknown_analysis_is_404(self, client):
        assert client.get("/api/admin/controls",
                          params={"analysis_id": "nope"}).status_code == 404


class TestAccountTransactions:
    def test_history_newest_first_with_totals(self, client):
        r = client.get("/api/accounts/ACC1/transactions", params={"analysis_id": "an1"})
        assert r.status_code == 200
        body = r.json()
        assert [t["transaction_id"] for t in body["transactions"]] == ["TX3", "TX2", "TX1"]
        assert body["totals"] == {"incoming_count": 2, "incoming_volume": 1200.0,
                                  "outgoing_count": 1, "outgoing_volume": 1000.0}
        by_id = {t["transaction_id"]: t for t in body["transactions"]}
        assert by_id["TX1"]["direction"] == "outgoing"
        assert by_id["TX2"]["direction"] == "incoming"

    def test_limit_caps_page_but_not_totals(self, client):
        body = client.get("/api/accounts/ACC1/transactions",
                          params={"analysis_id": "an1", "limit": 1}).json()
        assert body["count"] == 1
        assert body["totals"]["incoming_count"] == 2

    def test_unknown_analysis_or_account_is_404(self, client):
        assert client.get("/api/accounts/ACC1/transactions",
                          params={"analysis_id": "nope"}).status_code == 404
        assert client.get("/api/accounts/ACC99/transactions",
                          params={"analysis_id": "an1"}).status_code == 404
