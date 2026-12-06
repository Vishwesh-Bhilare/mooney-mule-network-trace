"""Validation and normalisation of uploaded transaction CSVs to the canonical schema."""
from __future__ import annotations

import pandas as pd

REQUIRED = ["transaction_id", "source_account", "destination_account", "amount", "timestamp"]
OPTIONAL_DEFAULTS = {"transaction_type": "TRANSFER", "channel": "UNKNOWN"}


class ValidationError(ValueError):
    pass


def normalise(df: pd.DataFrame):
    """Return (clean_df, report). Rejected rows are counted by reason, never silently dropped."""
    missing = [c for c in REQUIRED if c not in df.columns]
    if missing:
        raise ValidationError(f"missing required columns: {missing}")
    df = df.copy()
    report = {"rows_in": int(len(df)), "rejected": {}}

    def reject(mask, reason):
        n = int(mask.sum())
        if n:
            report["rejected"][reason] = n
        return df[~mask]

    for c, v in OPTIONAL_DEFAULTS.items():
        if c not in df.columns:
            df[c] = v
    df["timestamp"] = pd.to_datetime(df["timestamp"], errors="coerce")
    df["amount"] = pd.to_numeric(df["amount"], errors="coerce")
    df["source_account"] = df["source_account"].astype(str).str.strip()
    df["destination_account"] = df["destination_account"].astype(str).str.strip()
    df = reject(df["timestamp"].isna() | df["amount"].isna(), "unparseable timestamp/amount")
    df = reject(df["amount"] <= 0, "non-positive amount")
    df = reject(df["source_account"] == df["destination_account"], "self-transfer")
    df = reject(df["transaction_id"].duplicated(keep="first"), "duplicate transaction_id")
    keep = REQUIRED + list(OPTIONAL_DEFAULTS) + (["label"] if "label" in df.columns else [])
    df = df[keep].sort_values(["timestamp", "transaction_id"]).reset_index(drop=True)
    df["t"] = (df["timestamp"] - pd.Timestamp("1970-01-01")) / pd.Timedelta(seconds=1)
    report["rows_out"] = int(len(df))
    return df, report
