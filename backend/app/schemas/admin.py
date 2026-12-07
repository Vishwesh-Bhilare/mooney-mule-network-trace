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


class GenerateComplaintRequest(BaseModel):
    analysis_id: str


class VerifyComplaintRequest(BaseModel):
    decision: str  # verified | rejected
    notes: str | None = None
    checklist: dict[str, bool] | None = None


class FileComplaintRequest(BaseModel):
    external_reference: str | None = None
    notes: str | None = None
