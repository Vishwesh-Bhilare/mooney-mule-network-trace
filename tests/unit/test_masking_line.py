"""masking_line: tokenising, vault, un-masking, the TRACE-side guards, and the business-model rules."""
from __future__ import annotations

import ast
import json
from pathlib import Path

import pandas as pd
import pytest

from business_model import plans
from masking_line import jobs
from masking_line.analysis_side import NotMaskedError, analyse_masked, require_masked
from masking_line.masker import LeakError, MaskingError, leak_check, mask_dataframe
from masking_line.tokens import is_token
from masking_line.unmasker import UnmaskError, unmask_frame, unmask_obj, unmask_text
from masking_line.vault import Vault, VaultError

PASS = "correct horse battery"


def raw_frame(**extra):
    df = pd.DataFrame({
        "transaction_id": ["UTR001", "UTR002", "UTR003"],
        "source_account": ["000123456789", "000123456789", "998877665544"],
        "destination_account": ["998877665544", "555000111222", "000123456789"],
        "amount": ["1000.50", "250", "75"],
        "timestamp": ["2026-01-01 10:00:00", "2026-01-01 11:00:00", "2026-01-02 09:00:00"],
        "transaction_type": ["TRANSFER"] * 3, "channel": ["UPI", "IMPS", "NEFT"]})
    for k, v in extra.items():
        df[k] = v
    return df


class TestMasker:
    def test_same_account_same_token_across_columns(self):
        m, _ = mask_dataframe(raw_frame(), Vault())
        assert m.source_account[0] == m.source_account[1] == m.destination_account[2]
        assert m.source_account[2] == m.destination_account[0]

    def test_tokens_have_the_expected_shape_and_no_raw_value_survives(self):
        m, rep = mask_dataframe(raw_frame(), Vault())
        for col in ("transaction_id", "source_account", "destination_account"):
            assert m[col].map(is_token).all()
        raw_vals = {"000123456789", "998877665544", "555000111222", "UTR001", "UTR002", "UTR003"}
        assert not raw_vals & set(m.to_numpy().ravel())
        assert rep["leak_check"]["passed"] and rep["tokenised"] == {"ACC": 3, "TXN": 3}

    def test_leading_zeros_are_not_lost(self):
        v = Vault()
        m, _ = mask_dataframe(raw_frame(), v)
        assert v.real_for(m.source_account[0]) == "000123456789"

    def test_only_allowlisted_columns_survive(self):
        m, rep = mask_dataframe(raw_frame(Customer_Name=["A", "B", "C"], phone=["1", "2", "3"], narration="x"), Vault())
        assert list(m.columns) == ["transaction_id", "source_account", "destination_account", "amount",
                                   "timestamp", "transaction_type", "channel"]
        assert set(rep["dropped_columns"]) == {"customer_name", "phone", "narration"}

    def test_headers_are_normalised(self):
        df = raw_frame().rename(columns={"source_account": " Source Account "})
        m, _ = mask_dataframe(df, Vault())
        assert "source_account" in m.columns

    def test_free_text_in_categorical_columns_is_replaced(self):
        m, rep = mask_dataframe(raw_frame(channel=["UPI", "paid to Rahul Sharma, flat 4b!!", "NEFT"]), Vault())
        assert list(m.channel) == ["UPI", "OTHER", "NEFT"] and rep["free_text_sanitised"] == {"channel": 1}

    def test_blank_identifiers_are_dropped_and_counted(self):
        df = raw_frame()
        df.loc[1, "destination_account"] = ""
        m, rep = mask_dataframe(df, Vault())
        assert len(m) == 2 and rep["dropped_rows"]["blank identifier/amount/timestamp"] == 1

    def test_missing_required_column(self):
        with pytest.raises(MaskingError, match="missing required columns"):
            mask_dataframe(raw_frame().drop(columns=["amount"]), Vault())

    def test_tokens_are_random_per_vault(self):
        a, _ = mask_dataframe(raw_frame(), Vault())
        b, _ = mask_dataframe(raw_frame(), Vault())
        assert list(a.source_account) != list(b.source_account)

    def test_leak_check_blocks_a_raw_value(self):
        m, _ = mask_dataframe(raw_frame(), Vault())
        m.loc[0, "channel"] = "000123456789"
        with pytest.raises(LeakError):
            leak_check(m, {"ACC": {"000123456789"}, "TXN": set()}, {"ACC": {}, "TXN": {}})


class TestVault:
    def test_roundtrip(self, tmp_path):
        v = Vault()
        v.assign("ACC", ["a", "b"])
        v.save(tmp_path / "v.enc", PASS)
        w = Vault.load(tmp_path / "v.enc", PASS)
        assert w.job_id == v.job_id and w.real_for(v._fwd["ACC"]["a"]) == "a"

    def test_ciphertext_contains_no_real_value(self, tmp_path):
        v = Vault()
        v.assign("ACC", ["000123456789"])
        v.save(tmp_path / "v.enc", PASS)
        assert b"000123456789" not in (tmp_path / "v.enc").read_bytes()

    def test_wrong_passphrase_and_tampering_are_rejected(self, tmp_path):
        v = Vault()
        v.assign("ACC", ["a"])
        v.save(tmp_path / "v.enc", PASS)
        with pytest.raises(VaultError):
            Vault.load(tmp_path / "v.enc", "wrong passphrase!!")
        doc = json.loads((tmp_path / "v.enc").read_text())
        doc["ciphertext"] = doc["ciphertext"][:-4] + "AAAA"
        (tmp_path / "t.enc").write_text(json.dumps(doc))
        with pytest.raises(VaultError):
            Vault.load(tmp_path / "t.enc", PASS)

    def test_short_passphrase_and_overwrite_refused(self, tmp_path):
        v = Vault()
        with pytest.raises(VaultError):
            v.save(tmp_path / "v.enc", "short")
        v.save(tmp_path / "v.enc", PASS)
        with pytest.raises(VaultError):
            v.save(tmp_path / "v.enc", PASS)

    def test_file_is_owner_only(self, tmp_path):
        Vault().save(tmp_path / "v.enc", PASS)
        assert (tmp_path / "v.enc").stat().st_mode & 0o077 == 0


class TestUnmask:
    def setup_method(self):
        self.v = Vault()
        self.m, _ = mask_dataframe(raw_frame(), self.v)
        self.t0 = self.m.source_account[0]

    def test_text(self):
        out, st = unmask_text(f"Account {self.t0} sent funds; see `{self.m.transaction_id[0]}`.", self.v)
        assert "000123456789" in out and "UTR001" in out and st["tokens_replaced"] == 2

    def test_nested_object_values_and_keys(self):
        out, _ = unmask_obj({"a": [{"id": self.t0}], self.t0: 1}, self.v)
        assert out == {"a": [{"id": "000123456789"}], "000123456789": 1}

    def test_unknown_token_is_an_error_in_strict_mode(self):
        with pytest.raises(UnmaskError):
            unmask_text("ACC_ZZZZZZ", self.v)
        assert unmask_text("ACC_ZZZZZZ", self.v, strict=False)[1]["unknown_tokens"] == 1

    def test_frame_columns_and_index(self):
        df = pd.DataFrame({"x": [1]}, index=[self.t0])
        df["acct"] = self.t0
        out = unmask_frame(df, self.v)
        assert out.index[0] == "000123456789" and out.acct.iloc[0] == "000123456789"

    def test_round_trip_restores_the_original_table(self):
        back = self.m.copy()
        for c in ("source_account", "destination_account", "transaction_id"):
            back[c] = back[c].map(self.v.real_for)
        pd.testing.assert_frame_equal(back, raw_frame())


class TestAnalysisSideGuards:
    def test_refuses_unmasked_data(self):
        with pytest.raises(NotMaskedError, match="NOT analysed"):
            require_masked(raw_frame())

    def test_accepts_masked_data(self):
        m, _ = mask_dataframe(raw_frame(), Vault())
        require_masked(m)

    def test_analysis_side_never_imports_the_vault(self):
        banned = {"masking_line.vault", "masking_line.unmasker", "masking_line.masker", "masking_line.jobs"}
        for name in ("analysis_side", "report", "tokens"):
            tree = ast.parse((Path(__file__).resolve().parents[2] / "masking_line" / f"{name}.py").read_text())
            for node in ast.walk(tree):
                mods = ([a.name for a in node.names] if isinstance(node, ast.Import)
                        else [node.module] if isinstance(node, ast.ImportFrom) and node.module else [])
                for mod in mods:
                    assert mod not in banned, f"{name}.py imports {mod}"
                    if isinstance(node, ast.ImportFrom) and node.module == "masking_line":
                        assert not {a.name for a in node.names} & {"vault", "unmasker", "masker", "jobs"}


class TestEndToEnd:
    def test_mask_analyse_unmask_files(self, tmp_path):
        from masking_line.demo import make_raw_bank_export
        raw = make_raw_bank_export(n_accounts=400, days=14, n_layering=2, n_cycle=1)
        raw.to_csv(tmp_path / "raw.csv", index=False)
        m = jobs.mask_file(str(tmp_path / "raw.csv"), str(tmp_path / "send"), PASS, vault_path=str(tmp_path / "keep" / "vault.enc"))
        sent = (tmp_path / "send" / jobs.MASKED_CSV).read_text()
        manifest = (tmp_path / "send" / jobs.MANIFEST).read_text()
        real_ids = set(raw["Source Account"].astype(str)) | set(raw["transaction_id"])
        assert not any(i in sent or i in manifest for i in list(real_ids)[:500])
        assert "Customer" not in sent and "salary" not in sent and "XBNK" not in sent
        jobs.analyse_file(str(tmp_path / "send" / jobs.MASKED_CSV), str(tmp_path / "trace"), m["job_id"])
        masked_report = (tmp_path / "trace" / f"{jobs.REPORT_MASKED}.json").read_text()
        assert not any(i in masked_report for i in real_ids)
        u = jobs.unmask_report_file(str(tmp_path / "trace" / f"{jobs.REPORT_MASKED}.json"),
                                    m["vault_path"], PASS, str(tmp_path / "result"))
        assert u["tokens_replaced"] > 0 and u["unknown_tokens"] == 0
        real_report = (tmp_path / "result" / f"{jobs.REPORT_REAL}.json").read_text()
        assert "ACC_" not in real_report and any(i in real_report for i in real_ids)

    def test_report_for_another_job_is_rejected(self, tmp_path):
        from masking_line.demo import make_raw_bank_export
        make_raw_bank_export(n_accounts=300, days=14, n_layering=1, n_cycle=1).to_csv(tmp_path / "raw.csv", index=False)
        a = jobs.mask_file(str(tmp_path / "raw.csv"), str(tmp_path / "a"), PASS)
        b = jobs.mask_file(str(tmp_path / "raw.csv"), str(tmp_path / "b"), PASS)
        jobs.analyse_file(str(tmp_path / "a" / jobs.MASKED_CSV), str(tmp_path / "ra"), a["job_id"])
        with pytest.raises(VaultError, match="vault is for job"):
            jobs.unmask_report_file(str(tmp_path / "ra" / f"{jobs.REPORT_MASKED}.json"), b["vault_path"], PASS, str(tmp_path / "x"))

    def test_row_limit(self, tmp_path, monkeypatch):
        raw_frame().to_csv(tmp_path / "raw.csv", index=False)
        monkeypatch.setattr(plans, "MAX_ROWS_PER_REPORT", 2)
        with pytest.raises(jobs.RowLimitExceeded):
            jobs.mask_file(str(tmp_path / "raw.csv"), str(tmp_path / "o"), PASS)


class TestBusinessModel:
    def test_threshold_is_strictly_greater_than(self):
        t = plans.API_THRESHOLD_TX_PER_MONTH
        assert plans.recommend_mode(t) == plans.MODE_MASKED_REPORT
        assert plans.recommend_mode(t + 1) == plans.MODE_API
        assert plans.recommend_mode(0) == plans.MODE_MASKED_REPORT

    def test_one_month_below_threshold_fits_one_report_job(self):
        assert plans.API_THRESHOLD_TX_PER_MONTH <= plans.MAX_ROWS_PER_REPORT

    def test_only_masked_mode_is_implemented(self):
        assert plans.IMPLEMENTED_MODES == (plans.MODE_MASKED_REPORT,)
        assert plans.plan_for(plans.API_THRESHOLD_TX_PER_MONTH + 1)["available_today"] is False

    @pytest.mark.parametrize("rows,band", [(1, "S"), (100_000, "S"), (100_001, "M"), (250_000, "M"), (250_001, "L"), (500_000, "L")])
    def test_bands(self, rows, band):
        assert plans.quote_report(rows)["band"] == band

    def test_over_the_cap_is_rejected(self):
        with pytest.raises(ValueError, match="exceeds"):
            plans.quote_report(500_001)

    def test_annual_plan_discount_and_waived_onboarding(self):
        q = plans.quote_annual(100_000)
        assert q["list_price_inr"] == 300_000 and q["price_inr"] == 240_000 and q["onboarding_fee_inr"] == 0

    def test_indian_grouping(self):
        assert plans.inr(1200000) == "₹12,00,000" and plans.inr(25000) == "₹25,000" and plans.inr(999) == "₹999"

    def test_bands_are_monotonic_and_end_at_the_cap(self):
        rows = [b.max_rows for b in plans.REPORT_BANDS]
        assert rows == sorted(rows) and rows[-1] == plans.MAX_ROWS_PER_REPORT
