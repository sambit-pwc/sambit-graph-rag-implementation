"""Fault injection used ONLY to exercise the SRE/RCA agents (ENABLE_CHAOS=1)."""
from __future__ import annotations

import random
import threading
import time

from src.config import SETTINGS


class ChaosError(Exception):
    def __init__(self, kind: str):
        super().__init__(kind)
        self.kind = kind  # "llm_429" | "cosmos_429" | "mcp_timeout"


_state = {"cosmos_latency_ms": 0.0, "llm_429_rate": 0.0, "cosmos_429_rate": 0.0, "error_rate": 0.0}
_lock = threading.Lock()


def set_chaos(**kw):
    with _lock:
        for k, v in kw.items():
            if k not in _state:
                raise KeyError(k)
            _state[k] = float(v)
    return dict(_state)


def get_chaos() -> dict:
    return dict(_state)


def inject(point: str):
    """point: 'retrieve' (Cosmos) or 'synthesize' (LLM)."""
    if not SETTINGS.enable_chaos:
        return
    if _state["error_rate"] and random.random() < _state["error_rate"]:
        raise ChaosError("mcp_timeout")
    if point == "retrieve":
        if _state["cosmos_latency_ms"]:
            time.sleep(_state["cosmos_latency_ms"] / 1000.0)
        if _state["cosmos_429_rate"] and random.random() < _state["cosmos_429_rate"]:
            raise ChaosError("cosmos_429")
    if point == "synthesize" and _state["llm_429_rate"] and random.random() < _state["llm_429_rate"]:
        raise ChaosError("llm_429")
