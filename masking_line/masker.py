"""Bank-side masking: raw transaction table -> masked table (+ vault holding the mapping).

Rules
- ALLOWLIST: only the canonical TRACE columns survive. Any other column (names, phone, IFSC, branch,
  narration, ...) is dropped, never passed through. Dropped column NAMES are reported, values never.
- Identifiers (source_account, destination_account, transaction_id) become random tokens, one token
  per real value, same token wherever the value appears. The model sees a graph, not accounts.
- Amount and timestamp stay as they are: detection needs real amounts and real time gaps.
- Free-text guard on the categorical columns (type / channel / label).
- Leak check before release: no raw identifier may appear in any masked identifier/categorical cell,
  and the mapping must be one-to-one.
"""
from __future__ import annotations

import re

import pandas as pd

from masking_line.tokens import IDENTIFIER_COLUMNS
from masking_line.vault import Vault

REQUIRED = ["transaction_id", "source_account", "destination_account", "amount", "timestamp"]
CATEGORICAL = ["transaction_type", "channel", "label"]
KEEP_AS_IS = ["amount", "timestamp"]
_SAFE_CATEGORY = re.compile(r"^[A-Za-z0-9 _\-/]{1,24}$")
MASKING_VERSION = 1


class MaskingError(ValueError):
    pass


class LeakError(MaskingError):
    """Raised if the masked output would still contain a raw identifier. Nothing is released."""


def _clean_header(c: str) -> str:
    return re.sub(r"\s+", "_", str(c).strip().lower())


def mask_dataframe(raw: pd.DataFrame, vault: Vault) -> tuple[pd.DataFrame, dict]:
    """Return (masked_df, masking_report). `raw` must have been read as strings (dtype=str) so that
    account numbers keep their leading zeros. The report holds counts and column names only."""
    df = raw.copy()
    df.columns = [_clean_header(c) for c in df.columns]
    missing = [c for c in REQUIRED if c not in df.columns]
    if missing:
        raise MaskingError(f"missing required columns: {missing}")
    report: dict = {"masking_version": MASKING_VERSION, "rows_in": int(len(df))}

    keep = REQUIRED + [c for c in CATEGORICAL if c in df.columns]
    report["dropped_columns"] = [c for c in df.columns if c not in keep]
    df = df[keep].astype(str).apply(lambda s: s.str.strip())

    blank = (df[list(IDENTIFIER_COLUMNS)] == "").any(axis=1) | (df["amount"] == "") | (df["timestamp"] == "")
    report["dropped_rows"] = {"blank identifier/amount/timestamp": int(blank.sum())}
    df = df[~blank].reset_index(drop=True)

    # raw identifiers of this job (tokens must never collide with any of them)
    raw_ids = {p: set() for p in set(IDENTIFIER_COLUMNS.values())}
    for col, prefix in IDENTIFIER_COLUMNS.items():
        raw_ids[prefix].update(df[col].unique())
    forbidden = set().union(*raw_ids.values())

    mapping: dict[str, dict[str, str]] = {}
    for prefix, values in raw_ids.items():
        mapping[prefix] = vault.assign(prefix, sorted(values), forbidden)

    masked = df.copy()
    for col, prefix in IDENTIFIER_COLUMNS.items():
        masked[col] = df[col].map(mapping[prefix])

    sanitised: dict[str, int] = {}
    for col in [c for c in CATEGORICAL if c in masked.columns]:
        bad = ~masked[col].str.match(_SAFE_CATEGORY)
        if bad.any():
            sanitised[col] = int(bad.sum())
            masked.loc[bad, col] = "OTHER"
    report["free_text_sanitised"] = sanitised
    report["tokenised"] = {p: len(m) for p, m in mapping.items()}
    report["rows_out"] = int(len(masked))
    report["leak_check"] = leak_check(masked, raw_ids, mapping)
    return masked, report


def leak_check(masked: pd.DataFrame, raw_ids: dict[str, set], mapping: dict[str, dict[str, str]]) -> dict:
    """Hard gate. Raises LeakError instead of returning a failed result."""
    every_raw = set().union(*raw_ids.values())
    checked = [c for c in masked.columns if c in IDENTIFIER_COLUMNS or c in CATEGORICAL]
    for c in checked:
        hit = every_raw.intersection(masked[c].unique())
        if hit:
            raise LeakError(f"masked column '{c}' still contains {len(hit)} raw identifier value(s); output withheld")
    for prefix, m in mapping.items():
        if len(set(m.values())) != len(m):
            raise LeakError(f"token collision in namespace {prefix}; output withheld")
    if any(c not in KEEP_AS_IS + CATEGORICAL + list(IDENTIFIER_COLUMNS) for c in masked.columns):
        raise LeakError("unexpected column in masked output; output withheld")
    return {"passed": True, "columns_checked": checked, "one_to_one": True}
