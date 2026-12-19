"""Bank-side un-masking: put real identifiers back into a masked report, using the vault."""
from __future__ import annotations

import pandas as pd

from masking_line.tokens import TOKEN_FULL, TOKEN_IN_TEXT
from masking_line.vault import Vault


class UnmaskError(ValueError):
    pass


class _Counter:
    def __init__(self, vault: Vault, strict: bool):
        self.vault, self.strict = vault, strict
        self.replaced = 0
        self.unknown = 0

    def text(self, s: str) -> str:
        def sub(m):
            real = self.vault.real_for(m.group(0))
            if real is None:
                self.unknown += 1
                return m.group(0)
            self.replaced += 1
            return real
        return TOKEN_IN_TEXT.sub(sub, s)

    def done(self) -> dict:
        if self.strict and self.unknown:
            raise UnmaskError(f"{self.unknown} token(s) are not in this vault; "
                              "the report probably belongs to a different job")
        return {"tokens_replaced": self.replaced, "unknown_tokens": self.unknown}


def unmask_text(text: str, vault: Vault, strict: bool = True) -> tuple[str, dict]:
    c = _Counter(vault, strict)
    out = c.text(text)
    return out, c.done()


def unmask_obj(obj, vault: Vault, strict: bool = True):
    """Recursively un-mask every string value AND dict key in a JSON-like structure."""
    c = _Counter(vault, strict)

    def walk(o):
        if isinstance(o, str):
            return c.text(o)
        if isinstance(o, list):
            return [walk(x) for x in o]
        if isinstance(o, dict):
            return {walk(k) if isinstance(k, str) else k: walk(v) for k, v in o.items()}
        return o

    out = walk(obj)
    return out, c.done()


def unmask_frame(df: pd.DataFrame, vault: Vault, strict: bool = True) -> pd.DataFrame:
    """Un-mask whole-cell tokens in every text column and in the index (e.g. a scores table)."""
    out = df.copy()

    def conv(series: pd.Series) -> pd.Series:
        def one(v):
            if isinstance(v, str) and TOKEN_FULL.match(v):
                real = vault.real_for(v)
                if real is None and strict:
                    raise UnmaskError("token not in this vault; the data probably belongs to a different job")
                return v if real is None else real
            return v
        return series.map(one)

    textual = lambda dt: pd.api.types.is_object_dtype(dt) or pd.api.types.is_string_dtype(dt)  # noqa: E731
    for col in out.columns:
        if textual(out[col].dtype):
            out[col] = conv(out[col])
    if textual(out.index.dtype):
        out.index = pd.Index(conv(pd.Series(out.index)).tolist(), name=out.index.name)
    return out
