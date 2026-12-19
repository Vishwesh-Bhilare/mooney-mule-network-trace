"""Token format shared by BOTH sides. No vault, no crypto, no pandas: safe for the TRACE side to import."""
from __future__ import annotations

import re

ALPHABET = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"          # Crockford base32: no I, L, O, U
CODE_CLASS = "0-9A-HJKMNP-TV-Z"
MIN_CODE_LEN, MAX_CODE_LEN = 6, 12

# What gets tokenised, per column. Same prefix = same namespace, so an account that sends in one
# row and receives in another is ONE token (the graph stays connected).
IDENTIFIER_COLUMNS = {"source_account": "ACC", "destination_account": "ACC", "transaction_id": "TXN"}
PREFIXES = tuple(sorted(set(IDENTIFIER_COLUMNS.values())))

TOKEN_FULL = re.compile(rf"^(?:{'|'.join(PREFIXES)})_[{CODE_CLASS}]{{{MIN_CODE_LEN},{MAX_CODE_LEN}}}$")
TOKEN_IN_TEXT = re.compile(
    rf"(?<![A-Z0-9_])(?:{'|'.join(PREFIXES)})_[{CODE_CLASS}]{{{MIN_CODE_LEN},{MAX_CODE_LEN}}}(?![A-Z0-9_])")


def is_token(value: str) -> bool:
    return bool(TOKEN_FULL.match(value))
