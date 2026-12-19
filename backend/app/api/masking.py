"""Masking-line demo API.

TRACE side  (/api/masking/trace/...): reads ONLY <job>/to_send (the masked file), writes ONLY <job>/trace.
Bank side   (/api/masking/bank/...) : DEMO ONLY. Runs the bank's masking tool and holds the vault on the
                                      same machine so the whole flow can be shown on one laptop.
                                      Disabled with TRACE_BANK_DEMO=0. In production the bank runs
                                      `python -m masking_line` at the bank and none of these endpoints exist.

Job layout (TRACE_MASKING_DIR, default ./masking_jobs; git-ignored):
  <job_id>/to_send/   masked_transactions.csv + manifest.json   <- the only things that leave the bank
  <job_id>/bank/      vault.enc                                 <- never read by TRACE-side endpoints
  <job_id>/trace/     report_masked.json|md, publish.json
  <job_id>/unmasked.json                                        <- marker only (time, counts); no real values
The raw upload is processed from a temp file that is deleted straight after masking. The un-masked report
is returned to the caller and not stored.
"""
from __future__ import annotations

import json
import logging
import os
import re
import shutil
import tempfile
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal

import pandas as pd
from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, Field

from backend.app.core.database import db_status
from business_model import plans
from intelligence.ingestion.loader import ValidationError
from masking_line import jobs
from masking_line.analysis_side import NotMaskedError, analyse_masked
from masking_line.demo import make_raw_bank_export
from masking_line.report import to_markdown
from masking_line.unmasker import UnmaskError
from masking_line.vault import VaultError, check_passphrase

logger = logging.getLogger("trace.masking")
router = APIRouter(prefix="/api/masking", tags=["masking-line"])

_JOB = re.compile(r"^[0-9a-f]{8}$")
SAMPLE_SIZES = {"small": 700, "standard": 2000}     # accounts -> about 15k / 40k transactions
BANK, SEND, TRACE = "bank", "to_send", "trace"


# ---------- helpers ----------
def jobs_dir() -> Path:
    return Path(os.getenv("TRACE_MASKING_DIR", "masking_jobs"))


def bank_demo_enabled() -> bool:
    return os.getenv("TRACE_BANK_DEMO", "1") != "0"


def require_bank_demo() -> None:
    if not bank_demo_enabled():
        raise HTTPException(403, "Bank-side demo endpoints are disabled on this server (TRACE_BANK_DEMO=0). "
                                 "In production the bank runs the masking tool on its own machines.")


def _job_path(job_id: str) -> Path:
    if not _JOB.match(job_id):
        raise HTTPException(404, "unknown job")
    p = jobs_dir() / job_id
    if not p.is_dir():
        raise HTTPException(404, "unknown job")
    return p


def _json(p: Path):
    return json.loads(p.read_text()) if p.exists() else None


def _write_json(p: Path, obj) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(obj, indent=1))


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def job_summary(job_id: str) -> dict:
    p = _job_path(job_id)
    man = _json(p / SEND / jobs.MANIFEST)
    if man is None:
        raise HTTPException(404, "unknown job")
    rep = _json(p / TRACE / f"{jobs.REPORT_MASKED}.json")
    return {
        "job_id": job_id, "created_at": man["created_at"], "rows": man["masking"]["rows_out"],
        "tokenised": man["masking"]["tokenised"], "dropped_columns": man["masking"]["dropped_columns"],
        "quote": man["business"]["quote"],
        "stages": {"masked": True, "analysed": rep is not None, "unmasked": (p / "unmasked.json").exists()},
        "vault_present": (p / BANK / jobs.VAULT).exists(),
        "publish": _json(p / TRACE / "publish.json") or {"status": "none"},
        "summary": rep["summary"] if rep else None,
    }


# ---------- config / business model ----------
@router.get("/config")
def config():
    return {"bank_demo_enabled": bank_demo_enabled(), "database": bool(db_status()),
            "threshold_tx_per_month": plans.API_THRESHOLD_TX_PER_MONTH,
            "max_rows_per_report": plans.MAX_ROWS_PER_REPORT, "sample_sizes": SAMPLE_SIZES}


@router.get("/plans")
def get_plans(monthly_tx: int | None = Query(None, ge=0, le=10_000_000_000)):
    """The two-mode business model; with monthly_tx, also which mode that volume falls into and its price."""
    return {"model": plans.describe(), "plan": plans.plan_for(monthly_tx) if monthly_tx is not None else None}


# ---------- jobs ----------
@router.get("/jobs")
def list_jobs():
    base = jobs_dir()
    out = []
    if base.is_dir():
        for d in base.iterdir():
            if _JOB.match(d.name) and (d / SEND / jobs.MANIFEST).exists():
                out.append(job_summary(d.name))
    return sorted(out, key=lambda j: j["created_at"], reverse=True)


@router.get("/jobs/{job_id}")
def get_job(job_id: str):
    return job_summary(job_id)


@router.delete("/jobs/{job_id}", dependencies=[Depends(require_bank_demo)])
def delete_job(job_id: str):
    shutil.rmtree(_job_path(job_id))
    return {"deleted": job_id}


# ---------- BANK SIDE (demo only) ----------
def _mask_into_job(raw_csv: Path, passphrase: str, monthly_tx: int | None) -> dict:
    try:
        check_passphrase(passphrase)
        raw_preview = pd.read_csv(raw_csv, dtype=str, keep_default_na=False, nrows=4)
    except (VaultError, ValueError) as e:
        raise HTTPException(422, str(e))
    base = jobs_dir()
    base.mkdir(parents=True, exist_ok=True)
    staging = Path(tempfile.mkdtemp(prefix=".staging-", dir=base))
    try:
        m = jobs.mask_file(str(raw_csv), str(staging / SEND), passphrase,
                           vault_path=str(staging / BANK / jobs.VAULT), declared_monthly_transactions=monthly_tx)
        os.replace(staging, base / m["job_id"])
    except (VaultError, ValueError) as e:     # MaskingError, RowLimitExceeded, CSV parse errors are ValueErrors
        shutil.rmtree(staging, ignore_errors=True)
        raise HTTPException(422, str(e))
    except Exception:
        shutil.rmtree(staging, ignore_errors=True)
        raise
    job_id = m["job_id"]
    masked_preview = pd.read_csv(base / job_id / SEND / jobs.MASKED_CSV, dtype=str, nrows=4)
    return {**job_summary(job_id), "masking": m["masking"], "plan": m["business"].get("plan"),
            "preview": {"raw": raw_preview.to_dict("records"), "masked": masked_preview.to_dict("records")}}


@router.post("/bank/mask", dependencies=[Depends(require_bank_demo)])
async def bank_mask(file: UploadFile = File(...), passphrase: str = Form(...), monthly_tx: int | None = Form(None)):
    with tempfile.TemporaryDirectory() as tmp:
        raw = Path(tmp) / "raw.csv"
        raw.write_bytes(await file.read())
        return _mask_into_job(raw, passphrase, monthly_tx)      # temp dir (and the raw copy) is deleted on exit


class SampleRequest(BaseModel):
    passphrase: str
    size: Literal["small", "standard"] = "small"
    monthly_tx: int | None = Field(None, ge=0)


@router.post("/bank/sample", dependencies=[Depends(require_bank_demo)])
def bank_sample(req: SampleRequest):
    """Generate a SYNTHETIC bank-style export (12-digit accounts, names, phones, IFSC) and mask it."""
    with tempfile.TemporaryDirectory() as tmp:
        raw = Path(tmp) / "raw.csv"
        make_raw_bank_export(n_accounts=SAMPLE_SIZES[req.size]).to_csv(raw, index=False)
        return _mask_into_job(raw, req.passphrase, req.monthly_tx)


class UnmaskRequest(BaseModel):
    passphrase: str


@router.post("/bank/unmask/{job_id}", dependencies=[Depends(require_bank_demo)])
def bank_unmask(job_id: str, body: UnmaskRequest):
    p = _job_path(job_id)
    vault, report = p / BANK / jobs.VAULT, p / TRACE / f"{jobs.REPORT_MASKED}.json"
    if not vault.exists():
        raise HTTPException(404, "no vault for this job on this server")
    if not report.exists():
        raise HTTPException(409, "TRACE has not produced a report for this job yet")
    try:
        real, stats = jobs.unmask_report(json.loads(report.read_text()), str(vault), body.passphrase)
    except VaultError as e:
        raise HTTPException(403, str(e))
    except UnmaskError as e:
        raise HTTPException(422, str(e))
    _write_json(p / "unmasked.json", {"at": _now(), **stats})
    return {"job_id": job_id, "stats": stats, "report": real, "markdown": to_markdown(real)}


# ---------- TRACE SIDE ----------
def _publish(job_id: str, dataset_id: str, analysis_id: str, filename: str, tx, validation, res) -> None:
    """Background: save the masked dataset + analysis so the normal TRACE screens can show it."""
    from backend.app import main as m      # lazy: main imports this module
    path = jobs_dir() / job_id / TRACE / "publish.json"
    state = {"status": "ready", "dataset_id": dataset_id, "analysis_id": analysis_id, "at": _now()}
    try:
        if not db_status():
            state.update(status="failed", detail="PostgreSQL is unavailable, so the other TRACE screens cannot list this "
                                                 "analysis. The masked report on this page is unaffected.")
        else:
            m._persist(m.persistence.save_dataset, dataset_id, filename, tx, validation)
            m._persist(m.persistence.save_analysis, analysis_id, dataset_id, res)
            m._mirror_graph(dataset_id, analysis_id, tx, res)
    except Exception as exc:   # never let a background task crash the server
        logger.warning("publish failed for job %s: %s", job_id, exc)
        state.update(status="failed", detail=str(exc)[:200])
    _write_json(path, state)


@router.post("/trace/analyse/{job_id}")
def trace_analyse(job_id: str, background: BackgroundTasks):
    """TRACE receives the masked file, refuses it if it is not masked, analyses it, writes a masked report."""
    p = _job_path(job_id)
    csv = p / SEND / jobs.MASKED_CSV
    if not csv.exists():
        raise HTTPException(404, "no masked file for this job")
    from backend.app import main as m      # lazy: main imports this module
    try:
        result = analyse_masked(pd.read_csv(csv, dtype=str, keep_default_na=False), job_id)
    except (NotMaskedError, ValidationError) as e:
        raise HTTPException(422, str(e))
    rep, tx, res, validation = result["report"], result["tx"], result["res"], result["validation"]
    (p / TRACE).mkdir(exist_ok=True)
    _write_json(p / TRACE / f"{jobs.REPORT_MASKED}.json", rep)
    (p / TRACE / f"{jobs.REPORT_MASKED}.md").write_text(to_markdown(rep))

    did, aid = uuid.uuid4().hex[:8], uuid.uuid4().hex[:8]
    m.DATASETS[did] = {"tx": tx, "report": validation}
    m.ANALYSES[aid] = {"status": "done", "dataset_id": did, "res": res, "tx": tx}
    _write_json(p / TRACE / "publish.json", {"status": "publishing", "dataset_id": did, "analysis_id": aid})
    background.add_task(_publish, job_id, did, aid, f"masked_{job_id}.csv", tx, validation, res)
    return {**job_summary(job_id), "validation": validation}


@router.get("/trace/report/{job_id}")
def trace_report(job_id: str, format: Literal["json", "md"] = "json"):
    p = _job_path(job_id)
    f = p / TRACE / f"{jobs.REPORT_MASKED}.{format}"
    if not f.exists():
        raise HTTPException(404, "TRACE has not produced a report for this job yet")
    return PlainTextResponse(f.read_text()) if format == "md" else json.loads(f.read_text())
