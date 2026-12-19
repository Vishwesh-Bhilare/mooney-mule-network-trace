"""TRACE side of the line: masked CSV in, masked report out.

HARD RULE: this module never imports masking_line.vault / unmasker / masker (a test enforces it).
It also refuses any file whose identifiers are not tokens, so raw data cannot be analysed by mistake.
"""
from __future__ import annotations

import pandas as pd

from intelligence.ingestion.loader import normalise
from intelligence.pipeline import run as run_pipeline
from masking_line.report import build_report
from masking_line.tokens import IDENTIFIER_COLUMNS, is_token


class NotMaskedError(ValueError):
    pass


def require_masked(df: pd.DataFrame) -> None:
    for col in IDENTIFIER_COLUMNS:
        if col not in df.columns:
            raise NotMaskedError(f"missing column '{col}'")
        vals = df[col].astype(str)
        bad = int((~vals.map(is_token)).sum())
        if bad:
            raise NotMaskedError(f"column '{col}' has {bad:,} value(s) that are not masking tokens; "
                                 "this looks like unmasked data and was NOT analysed")


def analyse_masked(masked: pd.DataFrame, job_id: str) -> dict:
    require_masked(masked)
    tx, validation = normalise(masked)
    res = run_pipeline(tx)
    return {"report": build_report(res, tx, job_id), "validation": validation, "res": res, "tx": tx}


def analyse_masked_csv(path: str, job_id: str) -> dict:
    return analyse_masked(pd.read_csv(path, dtype=str, keep_default_na=False), job_id)
