"""SRE agent: continuous health-check + circuit-breaker node.

Bounded by a pre-approved RUNBOOK (it can do nothing else):
  throttle_hops   : cap graph hop radius at 1 when rolling P95 breaches the threshold
  fallback_model  : route synthesis to the smaller fallback model on LLM/Cosmos HTTP 429 bursts
  open_breaker    : fail fast (cached-only mode) when the error rate breaches the threshold
It re-checks the triggering metric and only closes the incident when it clears (confirm-and-close).
Unresolved/novel incidents are escalated to the RCA agent via the on_alert callback.
"""
from __future__ import annotations

import threading
import time
import uuid
from collections import deque

import numpy as np

from src.config import HP, SETTINGS

RUNBOOK = {"p95_latency": "throttle_hops", "rate_limit": "fallback_model", "error_rate": "open_breaker"}
MIN_SAMPLES = 20


class SREAgent:
    def __init__(self, telemetry, on_alert=None):
        self.tel = telemetry
        self.on_alert = on_alert
        self.window: deque[dict] = deque(maxlen=60)
        self.http: deque[tuple[float, float]] = deque(maxlen=300)   # (ts, end-to-end ms incl. queueing)
        self._n_http = 0
        self.hop_cap = 3
        self.fallback_active = False
        self.breaker = "closed"            # closed | open | half_open
        self._opened_at = 0.0
        self._lock = threading.RLock()
        self.open_incidents: dict[str, dict] = {}
        self._last_alert: dict[str, float] = {}
        self._calm_since: float | None = None

    # ---- gate (called at the start of every query) -------------------------------------------
    def gate(self) -> dict:
        with self._lock:
            if self.breaker == "open" and time.time() - self._opened_at >= SETTINGS.breaker_cooldown_s:
                self.breaker = "half_open"
            return {"breaker": self.breaker, "hop_cap": self.hop_cap,
                    "model": SETTINGS.groq_fallback_model if self.fallback_active else SETTINGS.groq_model}

    # ---- record outcome of each request ----------------------------------------------------------
    def record(self, trace: dict):
        if trace["status"] == "blocked":
            return
        with self._lock:
            self.window.append({"ts": trace["ts"], "ms": trace["total_ms"], "err": trace["status"] == "error",
                                "rl": bool(trace.get("flags", {}).get("rate_limited") or trace.get("flags", {}).get("cosmos_throttled")),
                                "cache": bool(trace.get("cache_hit")), "degraded": trace["status"] == "degraded"})
            if self.breaker == "half_open":
                self.breaker = "closed" if not trace["status"] == "error" else "open"
                if self.breaker == "open":
                    self._opened_at = time.time()
                else:
                    self._close("error_rate", "half-open probe succeeded")
        self.evaluate()

    def record_http(self, ms: float, status: int):
        """End-to-end latency measured at the ASGI layer (includes thread-pool/event-loop queueing and
        cache hits). In-handler timings cannot see saturation; this can."""
        if status == 503:      # protective-mode responses are intentionally fast and must not mask the overload
            return
        with self._lock:
            self.http.append((time.time(), ms))
            self._n_http += 1
            do_eval = self._n_http % 10 == 0
        if do_eval:
            self.evaluate()

    def _stats(self):
        now = time.time()
        w = [x for x in self.window if not x["degraded"] and now - x["ts"] < 30][-30:]
        h = [ms for ts, ms in self.http if now - ts < 30][-100:]
        if len(w) < MIN_SAMPLES and len(h) < MIN_SAMPLES:
            return None
        if len(h) >= MIN_SAMPLES:
            p95 = float(np.percentile(h, 95))
        else:
            p95 = float(np.percentile([x["ms"] for x in w if not x["cache"]] or [0.0], 95))
        n = max(len(w), 1)
        return {"p95": p95, "err": sum(x["err"] for x in w) / n, "rl": sum(x["rl"] for x in w) / n, "n": len(w), "n_http": len(h)}

    def evaluate(self):
        with self._lock:
            s = self._stats()
            if not s:
                return
            if s["err"] >= SETTINGS.error_rate_threshold and self.breaker == "closed":
                self.breaker, self._opened_at = "open", time.time()
                self._act("error_rate", s["err"], SETTINGS.error_rate_threshold, "open_breaker")
            if s["rl"] >= 0.10 and not self.fallback_active:
                self.fallback_active = True
                self._act("rate_limit", s["rl"], 0.10, "fallback_model")
            if s["p95"] > SETTINGS.p95_threshold_ms and self.hop_cap > 1:
                self.hop_cap = 1
                self._act("p95_latency", s["p95"], SETTINGS.p95_threshold_ms, "throttle_hops")
            self._maybe_recover(s)

    def _maybe_recover(self, s):
        calm = s["p95"] < 0.6 * SETTINGS.p95_threshold_ms and s["err"] < 0.05 and s["rl"] < 0.02
        if not calm:
            self._calm_since = None
            return
        self._calm_since = self._calm_since or time.time()
        if time.time() - self._calm_since < SETTINGS.breaker_cooldown_s:
            return
        if self.hop_cap == 1:
            self.hop_cap = 3
            self._close("p95_latency", f"P95 {s['p95']:.0f}ms below recovery bound")
        if self.fallback_active:
            self.fallback_active = False
            self._close("rate_limit", "429 rate cleared")

    # ---- runbook execution + incident bookkeeping -----------------------------------------------
    def _act(self, trigger: str, value: float, threshold: float, action: str):
        if trigger in self.open_incidents:
            return
        inc = {"incident_id": f"INC-{uuid.uuid4().hex[:8]}", "ts": time.time(), "trigger": trigger,
               "metric_value": round(value, 4), "threshold": threshold, "runbook_action": action,
               "status": "mitigating", "rca_report": None}
        self.open_incidents[trigger] = inc
        self.tel.record_incident({**inc, "event": "opened"})
        now = time.time()
        if self.on_alert and now - self._last_alert.get(trigger, 0) > 10:
            self._last_alert[trigger] = now
            threading.Thread(target=self.on_alert, args=(inc,), daemon=True, name="rca-trigger").start()

    def _close(self, trigger: str, why: str):
        inc = self.open_incidents.pop(trigger, None)
        if inc:
            inc.update(status="resolved", resolved_ts=time.time(), resolution=why)
            self.tel.record_incident({**inc, "event": "resolved"})

    def tick(self):
        """Periodic health check (also lets the system recover when traffic stops)."""
        with self._lock:
            if self.breaker == "open" and time.time() - self._opened_at >= SETTINGS.breaker_cooldown_s:
                self.breaker = "half_open"
            s = self._stats() or {"p95": 0.0, "err": 0.0, "rl": 0.0, "n": 0}   # no recent traffic == calm
            self._maybe_recover(s)

    def state(self) -> dict:
        with self._lock:
            s = self._stats() or {}
            return {"breaker": self.breaker, "hop_cap": self.hop_cap, "fallback_model_active": self.fallback_active,
                    "window": s, "open_incidents": list(self.open_incidents.values()),
                    "effective_max_hops": min(HP.max_hops, self.hop_cap),
                    "thresholds": {"p95_ms": SETTINGS.p95_threshold_ms, "error_rate": SETTINGS.error_rate_threshold}}
