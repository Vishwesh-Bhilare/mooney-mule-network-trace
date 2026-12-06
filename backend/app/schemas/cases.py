"""Pydantic models for the cases API."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

Status = Literal["open", "in_review", "escalated", "closed"]


class CaseCreate(BaseModel):
    analysis_id: str
    network_id: str = Field(description="e.g. NET001 (from /api/networks)")
    title: str | None = None
    notes: str | None = None
    created_by: str | None = None


class CaseUpdate(BaseModel):
    status: Status | None = None
    notes: str | None = None
    title: str | None = None
