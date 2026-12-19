"""File-level steps of the line. mask_file / unmask_report_file run on the BANK side;
analyse_file runs on the TRACE side."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path

import pandas as pd

from business_model import plans
from masking_line.analysis_side import analyse_masked_csv
from masking_line.masker import mask_dataframe
from masking_line.report import to_markdown
from masking_line.unmasker import unmask_obj
from masking_line.vault import Vault, VaultError

MASKED_CSV = "masked_transactions.csv"
MANIFEST = "manifest.json"
VAULT = "vault.enc"
REPORT_MASKED = "report_masked"
REPORT_REAL = "report_unmasked"


class RowLimitExceeded(ValueError):
    pass


def _write_private(path: Path, text: str) -> None:
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(text)


def mask_file(input_csv: str, out_dir: str, passphrase: str, vault_path: str | None = None,
              declared_monthly_transactions: int | None = None) -> dict:
    """BANK SIDE. raw CSV -> out_dir/masked_transactions.csv + manifest.json, vault at vault_path.
    Only the masked CSV and the manifest are meant to leave the bank."""
    raw = pd.read_csv(input_csv, dtype=str, keep_default_na=False)
    if len(raw) > plans.MAX_ROWS_PER_REPORT:
        raise RowLimitExceeded(
            f"{len(raw):,} rows exceeds one report job ({plans.MAX_ROWS_PER_REPORT:,}). "
            "Split the file into slices (e.g. by week) and run one report per slice (transfers that span two slices "
            "cannot be linked), or wait for API access.")
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    vpath = Path(vault_path) if vault_path else out / VAULT
    if vpath.exists():
        raise VaultError(f"{vpath} already exists; refusing to overwrite a vault")

    vault = Vault()
    masked, mrep = mask_dataframe(raw, vault)
    if masked.empty:
        raise ValueError("no usable rows after masking")
    csv_path = out / MASKED_CSV
    masked.to_csv(csv_path, index=False)
    vault.save(vpath, passphrase)

    rows = len(masked)
    manifest = {
        "job_id": vault.job_id, "created_at": vault.created_at,
        "masked_file": MASKED_CSV, "masked_sha256": hashlib.sha256(csv_path.read_bytes()).hexdigest(),
        "masking": mrep,
        "business": {"mode": plans.MODE_MASKED_REPORT, "quote": plans.quote_report(rows)},
        "contains_real_identifiers": False,
    }
    if declared_monthly_transactions is not None:
        manifest["business"]["plan"] = plans.plan_for(declared_monthly_transactions)
    (out / MANIFEST).write_text(json.dumps(manifest, indent=1))
    manifest["vault_path"] = str(vpath)          # returned to the caller, not written into the manifest
    return manifest


def analyse_file(masked_csv: str, out_dir: str, job_id: str) -> dict:
    """TRACE SIDE. masked CSV -> report_masked.json / .md (masked ids only)."""
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    result = analyse_masked_csv(masked_csv, job_id)
    rep = result["report"]
    (out / f"{REPORT_MASKED}.json").write_text(json.dumps(rep, indent=1))
    (out / f"{REPORT_MASKED}.md").write_text(to_markdown(rep))
    return result


def unmask_report(rep: dict, vault_path: str, passphrase: str) -> tuple[dict, dict]:
    """BANK SIDE, in memory. masked report dict + vault -> (real report dict, stats). Writes nothing."""
    vault = Vault.load(vault_path, passphrase)
    if rep.get("job_id") != vault.job_id:
        raise VaultError(f"report is for job {rep.get('job_id')}, vault is for job {vault.job_id}")
    real, stats = unmask_obj(rep, vault)
    return real, {"job_id": vault.job_id, **stats}


def unmask_report_file(report_json: str, vault_path: str, passphrase: str, out_dir: str) -> dict:
    """BANK SIDE. masked report + vault -> report_unmasked.json / .md with real identifiers."""
    real, stats = unmask_report(json.loads(Path(report_json).read_text()), vault_path, passphrase)
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    _write_private(out / f"{REPORT_REAL}.json", json.dumps(real, indent=1))
    _write_private(out / f"{REPORT_REAL}.md", to_markdown(real))
    return {**stats, "written": [f"{REPORT_REAL}.json", f"{REPORT_REAL}.md"]}
