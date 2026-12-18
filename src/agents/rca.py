"""RCA agent: event-driven diagnostic LangGraph subgraph triggered by SRE alerts.

reconstruct -> correlate -> hypothesize -> validate (isolated re-run) -> report (markdown)
It proposes and validates a cause; it NEVER applies a fix (human decision).
"""
from __future__ import annotations

import statistics
import time
from pathlib import Path
from typing import Callable, TypedDict

from langgraph.graph import END, START, StateGraph

from src.config import SETTINGS


class RCAState(TypedDict, total=False):
    incident: dict
    failing: list
    baseline: list
    findings: dict
    hypothesis: dict
    validation: dict
    report_path: str
    report_md: str


STAGE_HYPOTHESES = {
    "retrieve": ("Graph traversal / Cosmos DB dependency is slow or throttled (RU/s exhaustion, HTTP 429, or hop radius too high).",
                 "Raise Cosmos RU/s or enable autoscale; keep SRE hop throttle (max_hops=1) until retrieve latency normalizes; review query plans for hub-node expansion."),
    "synthesize": ("LLM synthesis stage is slow or rate-limited (provider HTTP 429 / queueing).",
                   "Enable fallback model routing, raise provider rate-limit tier, and increase semantic cache TTL to shed repeat queries."),
    "mcp": ("An MCP tool call timed out or failed.",
            "Check MCP server health and timeouts; add retry-with-backoff and fall back to in-process traversal."),
    "link": ("Entity linking / terminology lookup is slow.", "Warm the terminology cache and check the clinical-terminology MCP server."),
    "verify": ("Citation verification is slow.", "Reduce claim count per answer or batch verification."),
}


def build_rca_graph(telemetry, rerunner: Callable[[str, str], float]):
    def reconstruct(s: RCAState) -> RCAState:
        recent = telemetry.window(180) or telemetry.recent(200)
        served = [t for t in recent if t["status"] in ("ok", "error", "degraded")]
        bad = [t for t in served if t["status"] == "error" or t["total_ms"] > SETTINGS.p95_threshold_ms * 0.5
               or t.get("flags", {}).get("rate_limited") or t.get("flags", {}).get("cosmos_throttled")]
        good = [t for t in served if t not in bad and not t.get("cache_hit")]
        if not good:  # no healthy window: use the fastest half as the reference
            ordered = sorted(served, key=lambda t: t["total_ms"])
            good = ordered[: max(1, len(ordered) // 2)]
        return {"failing": bad[-60:], "baseline": good[-100:]}

    def correlate(s: RCAState) -> RCAState:
        bad, good = s["failing"], s["baseline"]
        stages = sorted({k for t in bad + good for k in t.get("stage_ms", {})})
        def mean(ts, st):
            v = [t["stage_ms"][st] for t in ts if st in t.get("stage_ms", {})]
            return statistics.fmean(v) if v else 0.0
        delta = {st: {"failing_ms": round(mean(bad, st), 1), "baseline_ms": round(mean(good, st), 1),
                      "delta_ms": round(mean(bad, st) - mean(good, st), 1)} for st in stages}
        errors: dict[str, int] = {}
        for t in bad:
            if t.get("error"):
                errors[t["error"]] = errors.get(t["error"], 0) + 1
        f = lambda ts, k: statistics.fmean([t[k] for t in ts if t.get(k) is not None]) if ts else None
        findings = {
            "n_failing": len(bad), "n_baseline": len(good), "stage_delta": delta, "error_types": errors,
            "rate_limited": sum(bool(t.get("flags", {}).get("rate_limited")) for t in bad),
            "cosmos_throttled": sum(bool(t.get("flags", {}).get("cosmos_throttled")) for t in bad),
            "mcp_errors": sum(t.get("mcp_errors", 0) for t in bad),
            "faithfulness_failing": f(bad, "faithfulness"), "faithfulness_baseline": f(good, "faithfulness"),
            "hops_used_failing": f(bad, "hops_used"), "hops_used_baseline": f(good, "hops_used"),
            "sample_queries": sorted({t["query"] for t in bad if t.get("query")})[:3],
        }
        return {"findings": findings}

    def hypothesize(s: RCAState) -> RCAState:
        fd = s["findings"]
        if fd["n_failing"] == 0:
            return {"hypothesis": {"stage": None, "statement": "No failing requests found in the telemetry window; alert may be stale or already cleared.",
                                   "remediation": "No action. Keep monitoring.", "confidence": "low"}}
        stage = None
        if fd["mcp_errors"] or "mcp_timeout" in fd["error_types"]:
            stage = "mcp"
        elif fd["cosmos_throttled"] and fd["stage_delta"].get("retrieve", {}).get("delta_ms", 0) >= 0:
            stage = "retrieve"
        elif fd["rate_limited"]:
            stage = "synthesize"
        else:
            ranked = sorted(fd["stage_delta"].items(), key=lambda kv: -kv[1]["delta_ms"])
            stage = ranked[0][0] if ranked else None
        stmt, fix = STAGE_HYPOTHESES.get(stage, ("Unclear; no stage dominates the latency delta.", "Collect more telemetry."))
        return {"hypothesis": {"stage": stage, "statement": stmt, "remediation": fix,
                               "confidence": "medium" if stage else "low"}}

    def validate(s: RCAState) -> RCAState:
        h, fd = s["hypothesis"], s["findings"]
        stage = h.get("stage")
        queries = fd["sample_queries"]
        if not stage or stage == "mcp" or not queries:
            return {"validation": {"method": "none", "result": "not_validated",
                                   "detail": "No isolated re-run possible for this hypothesis; treat as UNVALIDATED."}}
        base = fd["stage_delta"].get(stage, {}).get("baseline_ms", 0.0)
        runs = []
        for q in queries:
            for _ in range(3):
                try:
                    runs.append(rerunner(stage, q))
                except Exception as ex:
                    runs.append(float("inf") if "429" in str(ex) or getattr(ex, "kind", "") else float("nan"))
        finite = [r for r in runs if r == r and r != float("inf")]
        med = statistics.median(finite) if finite else float("inf")
        reproduced = (med > max(2.0 * base, base + 50)) or (len(finite) < len(runs) / 2)
        return {"validation": {"method": f"isolated re-run of stage '{stage}' x{len(runs)} on failing queries",
                               "baseline_ms": round(base, 1), "rerun_median_ms": None if med == float("inf") else round(med, 1),
                               "failed_runs": len(runs) - len(finite),
                               "result": "confirmed" if reproduced else "not_reproducible",
                               "detail": ("Fault reproduces in isolation: cause is in this stage/dependency." if reproduced else
                                          "Stage is healthy when re-run in isolation: the fault was transient or load-induced; treat as UNCONFIRMED.")}}

    def report(s: RCAState) -> RCAState:
        inc, fd, h, v = s["incident"], s["findings"], s["hypothesis"], s["validation"]
        ts = time.strftime("%Y-%m-%d %H:%M:%S UTC", time.gmtime())
        rows = "\n".join(f"| {k} | {d['baseline_ms']} | {d['failing_ms']} | {d['delta_ms']} |" for k, d in fd["stage_delta"].items())
        md = f"""# Root Cause Analysis: {inc['incident_id']}

*Generated automatically by the RCA agent at {ts}. Proposed fixes require human review; the agent never applies them.*

## Trigger
- SRE alert: **{inc['trigger']}** (value {inc['metric_value']} vs threshold {inc['threshold']})
- Runbook action taken by SRE agent: `{inc['runbook_action']}`

## Evidence (telemetry correlation)
- Failing/slow requests analysed: {fd['n_failing']} (baseline: {fd['n_baseline']})
- Error types: {fd['error_types'] or 'none'}; LLM rate-limited: {fd['rate_limited']}; Cosmos throttled: {fd['cosmos_throttled']}; MCP errors: {fd['mcp_errors']}
- Faithfulness failing vs baseline: {fd['faithfulness_failing']} vs {fd['faithfulness_baseline']}
- Mean hops used failing vs baseline: {fd['hops_used_failing']} vs {fd['hops_used_baseline']}

| Stage | Baseline ms | Failing ms | Delta ms |
|---|---|---|---|
{rows}

## Hypothesis (stage: `{h.get('stage')}`, confidence: {h['confidence']})
{h['statement']}

## Validation
- Method: {v['method']}
- Result: **{v['result']}**
- Detail: {v['detail']}
{('- Baseline stage latency: ' + str(v.get('baseline_ms')) + ' ms; isolated re-run median: ' + str(v.get('rerun_median_ms')) + ' ms; failed runs: ' + str(v.get('failed_runs'))) if v.get('baseline_ms') is not None else ''}

## Suggested remediation (for human review)
{h['remediation']}

## Sample failing queries
{chr(10).join('- ' + q for q in fd['sample_queries']) or '- n/a'}
"""
        out_dir = Path(SETTINGS.var_dir) / "rca"
        out_dir.mkdir(parents=True, exist_ok=True)
        path = out_dir / f"{inc['incident_id']}.md"
        path.write_text(md, encoding="utf-8")
        return {"report_md": md, "report_path": str(path)}

    g = StateGraph(RCAState)
    for name, fn in [("reconstruct", reconstruct), ("correlate", correlate), ("hypothesize", hypothesize),
                     ("validate", validate), ("report", report)]:
        g.add_node(name, fn)
    g.add_edge(START, "reconstruct")
    g.add_edge("reconstruct", "correlate")
    g.add_edge("correlate", "hypothesize")
    g.add_edge("hypothesize", "validate")
    g.add_edge("validate", "report")
    g.add_edge("report", END)
    return g.compile()
