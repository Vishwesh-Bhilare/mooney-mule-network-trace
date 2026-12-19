"""Masking-line API: bank side (demo) + TRACE side, end to end, no database, no Neo4j."""
from __future__ import annotations

import io
import json
import shutil

import pytest

from backend.app import main as app_main
from backend.app.api import masking
from masking_line.demo import make_raw_bank_export

PASS = "demo-passphrase-123"


@pytest.fixture()
def mclient(client, tmp_path, monkeypatch):
    monkeypatch.setenv("TRACE_MASKING_DIR", str(tmp_path / "jobs"))
    monkeypatch.delenv("TRACE_BANK_DEMO", raising=False)
    persisted = []
    monkeypatch.setattr(app_main, "_persist", lambda fn, *a: persisted.append(fn.__name__))
    monkeypatch.setattr(app_main, "_mirror_graph", lambda *a, **k: persisted.append("mirror"))
    monkeypatch.setattr(masking, "db_status", lambda: True)
    client.persisted = persisted
    return client


@pytest.fixture(scope="module")
def raw_csv() -> tuple[bytes, set[str]]:
    raw = make_raw_bank_export(n_accounts=300, days=14, n_layering=2, n_cycle=1)
    ids = set(raw["Source Account"]) | set(raw["Destination Account"]) | set(raw["transaction_id"])
    return raw.to_csv(index=False).encode(), ids


def mask(c, raw: bytes, **form):
    return c.post("/api/masking/bank/mask", files={"file": ("raw.csv", io.BytesIO(raw), "text/csv")},
                  data={"passphrase": PASS, **form})


class TestConfigAndPlans:
    def test_config(self, mclient):
        j = mclient.get("/api/masking/config").json()
        assert j["bank_demo_enabled"] and j["threshold_tx_per_month"] == 500_000 and j["max_rows_per_report"] == 500_000

    def test_plans_routing(self, mclient):
        small = mclient.get("/api/masking/plans", params={"monthly_tx": 120_000}).json()["plan"]
        big = mclient.get("/api/masking/plans", params={"monthly_tx": 500_001}).json()["plan"]
        assert small["recommended_mode"] == "masked_report" and small["per_report"]["band"] == "M"
        assert big["recommended_mode"] == "api" and big["available_today"] is False

    def test_plans_without_volume(self, mclient):
        j = mclient.get("/api/masking/plans").json()
        assert j["plan"] is None and j["model"]["modes"]["masked_report"]["implemented"] is True


class TestBankMask:
    def test_mask_upload(self, mclient, raw_csv):
        raw, ids = raw_csv
        r = mask(mclient, raw, monthly_tx="120000")
        assert r.status_code == 200, r.text
        j = r.json()
        assert j["stages"] == {"masked": True, "analysed": False, "unmasked": False}
        assert j["masking"]["leak_check"]["passed"] and j["vault_present"]
        assert "customer_name" in j["dropped_columns"] and j["quote"]["price_inr"] > 0
        assert j["preview"]["raw"][0]["Customer Name"].startswith("Customer")          # bank sees its own data
        assert not any(v in ids for row in j["preview"]["masked"] for v in row.values())  # masked rows are clean

    def test_masked_files_hold_no_real_value(self, mclient, raw_csv, tmp_path):
        raw, ids = raw_csv
        job = mask(mclient, raw).json()["job_id"]
        sent = tmp_path / "jobs" / job / "to_send"
        text = (sent / "masked_transactions.csv").read_text() + (sent / "manifest.json").read_text()
        assert not any(i in text for i in list(ids)[:400])
        assert not any(f.name == "raw.csv" for f in (tmp_path / "jobs").rglob("*"))   # raw upload is not kept

    def test_short_passphrase_rejected(self, mclient, raw_csv):
        r = mclient.post("/api/masking/bank/mask", files={"file": ("raw.csv", io.BytesIO(raw_csv[0]))},
                         data={"passphrase": "short"})
        assert r.status_code == 422 and "passphrase" in r.json()["detail"]

    def test_missing_columns_rejected_and_nothing_left_behind(self, mclient, tmp_path):
        r = mclient.post("/api/masking/bank/mask", files={"file": ("x.csv", io.BytesIO(b"a,b\n1,2\n"))}, data={"passphrase": PASS})
        assert r.status_code == 422 and "missing required columns" in r.json()["detail"]
        assert mclient.get("/api/masking/jobs").json() == []
        assert not [p for p in (tmp_path / "jobs").iterdir()]

    def test_sample(self, mclient):
        r = mclient.post("/api/masking/bank/sample", json={"passphrase": PASS, "size": "small"})
        assert r.status_code == 200 and r.json()["rows"] > 10_000

    def test_bank_endpoints_can_be_switched_off(self, mclient, raw_csv, monkeypatch):
        monkeypatch.setenv("TRACE_BANK_DEMO", "0")
        assert mask(mclient, raw_csv[0]).status_code == 403
        assert mclient.post("/api/masking/bank/sample", json={"passphrase": PASS}).status_code == 403
        assert mclient.get("/api/masking/config").json()["bank_demo_enabled"] is False


class TestTraceSide:
    def test_analyse_then_report(self, mclient, raw_csv):
        raw, ids = raw_csv
        job = mask(mclient, raw).json()["job_id"]
        r = mclient.post(f"/api/masking/trace/analyse/{job}")
        assert r.status_code == 200, r.text
        j = r.json()
        assert j["stages"]["analysed"] and j["summary"]["networks_flagged"] >= 1
        rep = mclient.get(f"/api/masking/trace/report/{job}")
        md = mclient.get(f"/api/masking/trace/report/{job}", params={"format": "md"})
        assert rep.status_code == md.status_code == 200
        assert not any(i in rep.text or i in md.text for i in ids)         # TRACE only ever holds tokens
        assert "ACC_" in rep.text

    def test_publish_makes_it_available_to_the_other_screens(self, mclient, raw_csv):
        job = mask(mclient, raw_csv[0]).json()["job_id"]
        mclient.post(f"/api/masking/trace/analyse/{job}")             # background task runs before the call returns
        pub = mclient.get(f"/api/masking/jobs/{job}").json()["publish"]
        assert pub["status"] == "ready" and pub["analysis_id"] in app_main.ANALYSES
        assert mclient.persisted[:2] == ["save_dataset", "save_analysis"]

    def test_publish_reports_a_missing_database(self, mclient, raw_csv, monkeypatch):
        monkeypatch.setattr(masking, "db_status", lambda: False)
        job = mask(mclient, raw_csv[0]).json()["job_id"]
        mclient.post(f"/api/masking/trace/analyse/{job}")
        pub = mclient.get(f"/api/masking/jobs/{job}").json()["publish"]
        assert pub["status"] == "failed" and "PostgreSQL" in pub["detail"] and mclient.persisted == []

    def test_trace_side_works_without_the_bank_folder(self, mclient, raw_csv, tmp_path):
        """TRACE-side endpoints never touch the vault: delete the whole bank/ folder and they still work."""
        job = mask(mclient, raw_csv[0]).json()["job_id"]
        shutil.rmtree(tmp_path / "jobs" / job / "bank")
        assert mclient.post(f"/api/masking/trace/analyse/{job}").status_code == 200
        assert mclient.get(f"/api/masking/trace/report/{job}").status_code == 200

    def test_refuses_unmasked_data(self, mclient, raw_csv, tmp_path):
        job = mask(mclient, raw_csv[0]).json()["job_id"]
        import pandas as pd
        canon = pd.read_csv(io.BytesIO(raw_csv[0]), dtype=str).rename(columns={
            "Source Account": "source_account", "Destination Account": "destination_account",
            "Amount": "amount", "Timestamp": "timestamp"})
        canon.to_csv(tmp_path / "jobs" / job / "to_send" / "masked_transactions.csv", index=False)   # swap in raw ids
        r = mclient.post(f"/api/masking/trace/analyse/{job}")
        assert r.status_code == 422 and "NOT analysed" in r.json()["detail"]

    def test_report_before_analysis_is_404(self, mclient, raw_csv):
        job = mask(mclient, raw_csv[0]).json()["job_id"]
        assert mclient.get(f"/api/masking/trace/report/{job}").status_code == 404


class TestUnmask:
    def analysed_job(self, c, raw):
        job = mask(c, raw).json()["job_id"]
        c.post(f"/api/masking/trace/analyse/{job}")
        return job

    def test_round_trip_restores_real_ids(self, mclient, raw_csv):
        raw, ids = raw_csv
        job = self.analysed_job(mclient, raw)
        r = mclient.post(f"/api/masking/bank/unmask/{job}", json={"passphrase": PASS})
        assert r.status_code == 200, r.text
        j = r.json()
        assert j["stats"]["tokens_replaced"] > 0 and j["stats"]["unknown_tokens"] == 0
        text = json.dumps(j["report"]) + j["markdown"]
        assert "ACC_" not in text and any(i in text for i in ids)
        assert mclient.get(f"/api/masking/jobs/{job}").json()["stages"]["unmasked"] is True

    def test_wrong_passphrase(self, mclient, raw_csv):
        job = self.analysed_job(mclient, raw_csv[0])
        r = mclient.post(f"/api/masking/bank/unmask/{job}", json={"passphrase": "not the right one"})
        assert r.status_code == 403 and "passphrase" in r.json()["detail"]

    def test_needs_a_report_first(self, mclient, raw_csv):
        job = mask(mclient, raw_csv[0]).json()["job_id"]
        assert mclient.post(f"/api/masking/bank/unmask/{job}", json={"passphrase": PASS}).status_code == 409

    def test_unmasked_report_is_not_stored(self, mclient, raw_csv, tmp_path):
        raw, ids = raw_csv
        job = self.analysed_job(mclient, raw)
        mclient.post(f"/api/masking/bank/unmask/{job}", json={"passphrase": PASS})
        for f in (tmp_path / "jobs" / job).rglob("*"):
            if f.is_file() and f.name != "vault.enc":
                assert not any(i in f.read_text(errors="ignore") for i in list(ids)[:300]), f


class TestJobs:
    def test_list_and_delete(self, mclient, raw_csv):
        job = mask(mclient, raw_csv[0]).json()["job_id"]
        assert [j["job_id"] for j in mclient.get("/api/masking/jobs").json()] == [job]
        assert mclient.delete(f"/api/masking/jobs/{job}").status_code == 200
        assert mclient.get(f"/api/masking/jobs/{job}").status_code == 404

    @pytest.mark.parametrize("bad", ["../etc", "ZZZZZZZZ", "12345", "deadbeef0"])
    def test_job_ids_are_validated(self, mclient, bad):
        assert mclient.get(f"/api/masking/jobs/{bad}").status_code in (404, 422)
