"""Observability agent: asynchronous post-execution telemetry node.
Streams a structured JSON trace per query (stage latencies, token burn, cache hit, faithfulness/recall)
to an append-only JSONL log (stand-in for Azure Cosmos DB / Monitor) and maintains rolling KPIs."""
from __future__ import annotations

import json
import queue
import threading
import time
from collections import deque
from pathlib import Path

import numpy as np

from src.config import SETTINGS


class TelemetryStore:
    def __init__(self, var_dir: Path | None = None, maxlen: int = 5000):
        self.dir = Path(var_dir or SETTINGS.var_dir) / "telemetry"
        self.dir.mkdir(parents=True, exist_ok=True)
        self.traces: deque[dict] = deque(maxlen=maxlen)
        self.incidents: list[dict] = []
        self._q: queue.Queue = queue.Queue(maxsize=20000)
        self._listeners = []
        self._t = threading.Thread(target=self._worker, daemon=True, name="telemetry-writer")
        self._t.start()

    def emit(self, trace: dict):
        """Non-blocking: the request path never waits on telemetry I/O."""
        self.traces.append(trace)
        for fn in self._listeners:
            try:
                fn(trace)
            except Exception:
                pass
        try:
            self._q.put_nowait(("traces.jsonl", trace))
        except queue.Full:
            pass

    def add_listener(self, fn):
        self._listeners.append(fn)

    def record_incident(self, incident: dict):
        self.incidents.append(incident)
        try:
            self._q.put_nowait(("incidents.jsonl", incident))
        except queue.Full:
            pass

    def _worker(self):
        files = {}
        while True:
            name, obj = self._q.get()
            f = files.get(name) or files.setdefault(name, open(self.dir / name, "a", buffering=1, encoding="utf-8"))
            f.write(json.dumps(obj, default=str) + "\n")

    def flush(self, timeout: float = 2.0):
        t0 = time.time()
        while not self._q.empty() and time.time() - t0 < timeout:
            time.sleep(0.01)
        time.sleep(0.05)

    def recent(self, n: int = 100) -> list[dict]:
        return list(self.traces)[-n:]

    def window(self, seconds: float) -> list[dict]:
        cut = time.time() - seconds
        return [t for t in list(self.traces) if t["ts"] >= cut]

    def metrics(self, traces: list[dict] | None = None) -> dict:
        tr = traces if traces is not None else list(self.traces)[-200:]
        served = [t for t in tr if t["status"] in ("ok", "degraded", "error")]
        if not served:
            return {"n": 0}
        lat = np.array([t["total_ms"] for t in served])
        def mean(key, sub=None, cond=lambda t: True):
            vals = [(t[key] if sub is None else t[key].get(sub)) for t in served if cond(t)]
            vals = [v for v in vals if v is not None]
            return round(float(np.mean(vals)), 4) if vals else None
        stage_names = sorted({s for t in served for s in t.get("stage_ms", {})})
        return {
            "n": len(served), "blocked": sum(1 for t in tr if t["status"] == "blocked"),
            "p50_ms": round(float(np.percentile(lat, 50)), 1), "p95_ms": round(float(np.percentile(lat, 95)), 1),
            "p99_ms": round(float(np.percentile(lat, 99)), 1),
            "error_rate": round(sum(t["status"] == "error" for t in served) / len(served), 4),
            "cache_hit_ratio": round(sum(bool(t.get("cache_hit")) for t in served) / len(served), 4),
            "faithfulness": mean("faithfulness", cond=lambda t: t["status"] == "ok" and not t.get("cache_hit")),
            "entity_recall_proxy": mean("entity_recall_proxy", cond=lambda t: t["status"] == "ok"),
            "token_reduction_pct": mean("tokens", "reduction_pct", cond=lambda t: t["status"] == "ok"),
            "stage_mean_ms": {s: round(float(np.mean([t["stage_ms"][s] for t in served if s in t.get("stage_ms", {})])), 2)
                              for s in stage_names},
        }


_TELEMETRY: TelemetryStore | None = None
_tlock = threading.Lock()


def get_telemetry() -> TelemetryStore:
    global _TELEMETRY
    with _tlock:
        if _TELEMETRY is None:
            _TELEMETRY = TelemetryStore()
        return _TELEMETRY
