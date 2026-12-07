"""Model evaluation results: a read-only view of experiments/results*.json.

The files are written by intelligence/evaluation/run.py (./run.sh eval), the only place labels
are used. This API serves the computed numbers as they are and never recomputes or edits them.
"""
from __future__ import annotations

import json
import math
import re
from datetime import datetime, timezone
from pathlib import Path

from fastapi import APIRouter, HTTPException

router = APIRouter(prefix="/api/evaluation", tags=["evaluation"])

EXPERIMENTS_DIR = Path(__file__).resolve().parents[3] / "experiments"
_NAME = re.compile(r"^results[A-Za-z0-9_\-]*\.json$")

COMMON_CAVEATS = [
    "Labels are used only by the evaluation script; the detection pipeline never reads them.",
    "The alert budget was fixed in advance, not derived from labels.",
    "Single run: no confidence intervals and no chronological train/test split yet.",
    "Scores rank accounts for review; they are not findings of wrongdoing. Hubs, marketplaces and payroll can look like mule activity.",
]
SYNTHETIC_CAVEATS = [
    "The data is synthetic. The generator and the detector share assumptions (fast forwarding, split amounts, cycles).",
    "Chain parameters (6h window, 2,000 minimum value, 3+ hop evidence) were chosen after looking at results on this dataset, so the figures are optimistic.",
]
AMLSIM_CAVEATS = [
    "AMLSim timestamps are simulation steps mapped to days (an assumption); hour-level forwarding logic cannot be evaluated at day resolution.",
    "Non-fraud AMLSim alerts act as hard negatives; only fraud alerts count as positives.",
]


def _clean(v):
    """NaN/inf are not valid JSON: turn them into null before serving."""
    if isinstance(v, float) and not math.isfinite(v):
        return None
    if isinstance(v, dict):
        return {k: _clean(x) for k, x in v.items()}
    if isinstance(v, list):
        return [_clean(x) for x in v]
    return v


def _load(path: Path) -> dict | None:
    try:
        data = json.loads(path.read_text())
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict) or not isinstance(data.get("account_level"), dict):
        return None
    return _clean(data)


def _label(name: str) -> str:
    if "amlsim" in name.lower():
        return "AMLSim run"
    if name == "results.json":
        return "Default run"
    return name[len("results"):-len(".json")].strip("_-") or name


def _modified(p: Path) -> str:
    return datetime.fromtimestamp(p.stat().st_mtime, tz=timezone.utc).isoformat()


@router.get("")
def runs():
    out = []
    if EXPERIMENTS_DIR.is_dir():
        for p in sorted(EXPERIMENTS_DIR.glob("results*.json")):
            if not _NAME.match(p.name):
                continue
            data = _load(p)
            if data is None:
                continue
            out.append({"name": p.name, "label": _label(p.name), "modified": _modified(p),
                        "data": data.get("data")})
    return {"runs": out}


@router.get("/{name}")
def run(name: str):
    if not _NAME.match(name):
        raise HTTPException(404, "unknown evaluation file")
    p = EXPERIMENTS_DIR / name
    if not p.is_file():
        raise HTTPException(404, "unknown evaluation file")
    data = _load(p)
    if data is None:
        raise HTTPException(500, f"{name} is not valid evaluation JSON")
    caveats = list(COMMON_CAVEATS)
    if "amlsim" in name.lower():
        caveats += AMLSIM_CAVEATS
    elif str(data.get("data", "")).upper().startswith("SYNTHETIC"):
        caveats += SYNTHETIC_CAVEATS
    return {"name": name, "label": _label(name), "modified": _modified(p), "caveats": caveats,
            "results": data}
