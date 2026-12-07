"""Pydantic models for the admin API."""
from __future__ import annotations

from pydantic import BaseModel


class LoginRequest(BaseModel):
    username: str
    password: str


class ControlRequest(BaseModel):
    analysis_id: str
    transaction_id: str | None = None
    reason: str | None = None
