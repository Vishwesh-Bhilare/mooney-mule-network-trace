"""Admin authentication for TRACE control actions.

Deliberately small and dependency-free: a single configured admin user
(ADMIN_USERNAME / ADMIN_PASSWORD from the environment) and stateless
HMAC-signed bearer tokens with an 8-hour expiry. This gates TRACE-internal
analyst/admin actions only (hold/report flags in the database) — it is not
a banking credential and never touches real accounts or transfers.

There is NO default password: when ADMIN_PASSWORD is unset, admin login is
disabled (check_credentials always fails and no token verifies). Set
ADMIN_PASSWORD (and ADMIN_SECRET) in .env / the environment to enable it.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import time

from fastapi import Header, HTTPException

TOKEN_TTL_S = 8 * 3600


def admin_username() -> str:
    return os.getenv("ADMIN_USERNAME", "admin123")


def _admin_password() -> str:
    return os.getenv("ADMIN_PASSWORD", "")


def _secret() -> str | None:
    """Signing secret, or None when neither ADMIN_SECRET nor ADMIN_PASSWORD is
    configured — in which case no token may verify (an empty/known key would
    let anyone forge one)."""
    return os.getenv("ADMIN_SECRET") or _admin_password() or None


def check_credentials(username: str, password: str) -> bool:
    configured = _admin_password()
    if not configured:
        return False
    return (hmac.compare_digest(username or "", admin_username())
            and hmac.compare_digest(password or "", configured))


def _b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _unb64(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def issue_token(username: str) -> str:
    payload = _b64(json.dumps(
        {"sub": username, "exp": int(time.time()) + TOKEN_TTL_S},
        separators=(",", ":")).encode())
    sig = hmac.new((_secret() or "").encode(), payload.encode(), hashlib.sha256).hexdigest()
    return f"{payload}.{sig}"


def verify_token(token: str) -> str | None:
    """Return the token's username if the signature is valid and unexpired, else None."""
    secret = _secret()
    if not secret:
        return None
    try:
        payload, sig = token.split(".", 1)
        expected = hmac.new(secret.encode(), payload.encode(), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(sig, expected):
            return None
        data = json.loads(_unb64(payload))
        if int(data["exp"]) <= int(time.time()) or data.get("sub") != admin_username():
            return None
        return data["sub"]
    except Exception:
        return None


def require_admin(authorization: str | None = Header(default=None)) -> str:
    """FastAPI dependency: the logged-in admin's username, or 401."""
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(401, "admin login required")
    user = verify_token(authorization[7:].strip())
    if user is None:
        raise HTTPException(401, "invalid or expired admin token")
    return user
