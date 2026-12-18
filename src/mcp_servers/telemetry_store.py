"""MCP server: mcp-telemetry-store (incident & metric querying for SRE/RCA agents)."""
from __future__ import annotations

import json
import time
from pathlib import Path

from src.config import SETTINGS


def _read(name: str, limit: int = 2000) -> list[dict]:
    from src.agents import observability as obs
    if obs._TELEMETRY is not None:           # same process: use in-memory store
        return list(obs._TELEMETRY.traces if name == "traces.jsonl" else obs._TELEMETRY.incidents)[-limit:]
    p = Path(SETTINGS.var_dir) / "telemetry" / name   # separate MCP server process: read the JSONL log
    if not p.exists():
        return []
    return [json.loads(l) for l in p.read_text(encoding="utf-8").splitlines()[-limit:] if l.strip()]


def query_metrics(window_s: float = 300.0) -> dict:
    """Aggregate latency / error / cache metrics over the trailing window."""
    from src.agents.observability import TelemetryStore
    cut = time.time() - window_s
    tr = [t for t in _read("traces.jsonl") if t["ts"] >= cut]
    return TelemetryStore.metrics(type("S", (), {"traces": tr})(), tr)  # reuse aggregation on a plain list


def list_incidents(limit: int = 20) -> list[dict]:
    """Most recent SRE incidents."""
    return _read("incidents.jsonl")[-limit:]


def get_trace(request_id: str) -> dict:
    """Fetch one structured query trace by request id."""
    for t in reversed(_read("traces.jsonl")):
        if t["request_id"] == request_id:
            return t
    return {"found": False}


def build_server():
    from mcp.server.fastmcp import FastMCP
    s = FastMCP("mcp-telemetry-store")
    for f in (query_metrics, list_incidents, get_trace):
        s.tool()(f)
    return s


if __name__ == "__main__":
    build_server().run()
