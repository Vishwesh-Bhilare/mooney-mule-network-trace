"""Fund-flow simulation API: POST a path + amount, get transfers + mule-path prediction.

Stateless and read-only: nothing is persisted, no real accounts are touched.
The scoring itself lives in intelligence/simulation/simulator.py and reuses
TRACE's temporal chain + pass-through detectors.
"""
from __future__ import annotations

from typing import Literal

from fastapi import APIRouter
from pydantic import BaseModel, Field

from intelligence.simulation.simulator import MODES, run_simulation

router = APIRouter(prefix="/api/simulate", tags=["simulation"])


class SimulateRequest(BaseModel):
    mode: Literal["direct", "layered", "fan_in", "scatter_gather", "tree"]
    total_amount: float = Field(ge=1000, le=5_000_000, description="Total funds X to move, in rupees")
    intermediaries: int = Field(default=3, ge=1, le=6, description="Layered mode: pass-through accounts in the chain")
    source_count: int = Field(default=4, ge=2, le=6, description="Fan-in mode: accounts whose funds are gathered together")
    split_count: int = Field(default=4, ge=2, le=6, description="Scatter mode: accounts the amount is split across")
    retention_pct: float = Field(default=2.0, ge=0, le=30, description="% each intermediary keeps before forwarding")
    delay_hours: float = Field(default=1.0, ge=0.05, le=72, description="Hours between hops")
    repeats: int = Field(default=1, ge=1, le=5, description="Run the same pattern this many times (separated in time)")
    tree_depth: int = Field(default=2, ge=1, le=3, description="Tree mode: branching levels below the origin (capped at 9 leaf accounts)")


@router.get("/modes")
def modes():
    return {"modes": [{"id": k, **v} for k, v in MODES.items()],
            "note": "Scores rank/simulate patterns for review; they are not findings of wrongdoing."}


@router.post("")
def simulate(req: SimulateRequest):
    return run_simulation(req.model_dump())
