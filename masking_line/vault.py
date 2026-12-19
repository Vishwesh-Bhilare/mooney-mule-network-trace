"""The vault: the ONLY place real identifiers and their tokens are connected.

Encrypted at rest (scrypt-derived key + Fernet/AES, authenticated). It is created on the bank side,
stays on the bank side, and is never read by anything on the TRACE analysis side.
"""
from __future__ import annotations

import base64
import hashlib
import json
import math
import os
import secrets
from datetime import datetime, timezone
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken

from masking_line.tokens import ALPHABET, MIN_CODE_LEN

MIN_PASSPHRASE_LEN = 12
FORMAT = "trace-vault"
FORMAT_VERSION = 1
_SCRYPT = {"n": 2 ** 15, "r": 8, "p": 1}


class VaultError(Exception):
    pass


def check_passphrase(passphrase: str) -> None:
    if not passphrase or len(passphrase) < MIN_PASSPHRASE_LEN:
        raise VaultError(f"vault passphrase must be at least {MIN_PASSPHRASE_LEN} characters")


def _key(passphrase: str, salt: bytes, n: int, r: int, p: int) -> bytes:
    raw = hashlib.scrypt(passphrase.encode("utf-8"), salt=salt, n=n, r=r, p=p,
                         maxmem=256 * 1024 * 1024, dklen=32)
    return base64.urlsafe_b64encode(raw)


def _code(length: int) -> str:
    n = secrets.randbits(5 * length)
    return "".join(ALPHABET[(n >> (5 * i)) & 31] for i in range(length))


class Vault:
    """real value <-> token, per namespace prefix (ACC, TXN). Tokens are random, not derived from the value."""

    def __init__(self, job_id: str | None = None, created_at: str | None = None):
        self.job_id = job_id or secrets.token_hex(4)
        self.created_at = created_at or datetime.now(timezone.utc).isoformat(timespec="seconds")
        self._fwd: dict[str, dict[str, str]] = {}   # prefix -> real -> token
        self._rev: dict[str, str] = {}              # token -> real (prefixes make tokens globally unique)

    # ---- assigning ----
    def assign(self, prefix: str, reals, forbidden: set[str] | None = None) -> dict[str, str]:
        """Return {real: token} for every value in `reals`, creating tokens for new ones.
        A token is never equal to any value in `forbidden` (the raw identifiers of this job)."""
        fwd = self._fwd.setdefault(prefix, {})
        forbidden = forbidden or set()
        new = [r for r in dict.fromkeys(reals) if r not in fwd]
        if new:
            length = max(MIN_CODE_LEN, math.ceil(math.log(100 * (len(fwd) + len(new)), 32)))
            for real in new:
                while True:
                    token = f"{prefix}_{_code(length)}"
                    if token not in self._rev and token not in forbidden:
                        break
                fwd[real] = token
                self._rev[token] = real
        return {r: fwd[r] for r in dict.fromkeys(reals)}

    # ---- looking up ----
    def real_for(self, token: str) -> str | None:
        return self._rev.get(token)

    def __contains__(self, token: str) -> bool:
        return token in self._rev

    def counts(self) -> dict[str, int]:
        return {p: len(m) for p, m in self._fwd.items()}

    # ---- persistence ----
    def save(self, path: str | Path, passphrase: str, overwrite: bool = False) -> None:
        check_passphrase(passphrase)
        path = Path(path)
        if path.exists() and not overwrite:
            raise VaultError(f"{path} already exists; refusing to overwrite a vault")
        path.parent.mkdir(parents=True, exist_ok=True)
        salt = secrets.token_bytes(16)
        payload = json.dumps({"job_id": self.job_id, "created_at": self.created_at, "maps": self._fwd},
                             separators=(",", ":")).encode("utf-8")
        blob = Fernet(_key(passphrase, salt, **_SCRYPT)).encrypt(payload).decode("ascii")
        doc = {"format": FORMAT, "version": FORMAT_VERSION, "job_id": self.job_id,
               "kdf": {"name": "scrypt", **_SCRYPT, "salt": base64.b64encode(salt).decode("ascii")},
               "ciphertext": blob}
        tmp = path.with_name(path.name + ".tmp")
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as f:
            json.dump(doc, f)
        os.replace(tmp, path)

    @classmethod
    def load(cls, path: str | Path, passphrase: str) -> "Vault":
        try:
            doc = json.loads(Path(path).read_text())
            if doc.get("format") != FORMAT or doc.get("version") != FORMAT_VERSION:
                raise VaultError("not a TRACE vault file (or unsupported version)")
            k = doc["kdf"]
            key = _key(passphrase, base64.b64decode(k["salt"]), k["n"], k["r"], k["p"])
            data = json.loads(Fernet(key).decrypt(doc["ciphertext"].encode("ascii")))
        except InvalidToken:
            raise VaultError("wrong passphrase, or the vault file was modified") from None
        except (KeyError, ValueError) as e:
            raise VaultError(f"unreadable vault file ({type(e).__name__})") from None
        v = cls(job_id=data["job_id"], created_at=data["created_at"])
        v._fwd = {p: dict(m) for p, m in data["maps"].items()}
        v._rev = {t: r for m in v._fwd.values() for r, t in m.items()}
        return v
