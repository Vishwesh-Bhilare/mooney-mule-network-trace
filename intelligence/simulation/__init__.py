"""Fund-flow simulation: build a synthetic transfer path, then score it with
TRACE's graph intelligence (temporal chains + pass-through) — see simulator.py.
"""
from intelligence.simulation.simulator import MODES, run_simulation

__all__ = ["MODES", "run_simulation"]
