# RCA report (incident drill)

> **Provenance:** produced by `scripts/incident_demo.py` against the local server with a *synthetic injected fault* (`ENABLE_CHAOS=1`). It demonstrates the SRE -> RCA pipeline; it is not a production outage.

## Timeline
```
07:12:16 baseline traffic (16 clients) for 12 s
07:12:29 baseline metrics: {"p95_ms": 639.0, "error_rate": 0.0, "n": 200}
07:12:29 FAULT INJECTED: Cosmos latency +2800 ms, 25% HTTP 429 on graph retrieval
07:12:29 SRE state -> breaker=closed hop_cap=3 fallback_model=False window={'p95': 700.7704928499378, 'err': 0.0, 'rl': 0.0, 'n': 30, 'n_http': 100}
07:12:32 SRE state -> breaker=closed hop_cap=1 fallback_model=True window={'p95': 2872.7610561001484, 'err': 0.1, 'rl': 0.1, 'n': 30, 'n_http': 100}
07:12:33 SRE state -> breaker=open hop_cap=1 fallback_model=True window={'p95': 2872.7610561001484, 'err': 0.0, 'rl': 0.0, 'n': 0, 'n_http': 100}
07:12:42 SRE state -> breaker=half_open hop_cap=1 fallback_model=True window={'p95': 2994.1888807997657, 'err': 0.0, 'rl': 0.0, 'n': 0, 'n_http': 100}
07:13:09 FAULT CLEARED; waiting for recovery
07:13:24 recovered after 14s: breaker closed, hop_cap restored to 3
```

## SRE incident events

| event | incident | trigger | value | threshold | runbook action |
|---|---|---|---|---|---|
| opened | INC-b5582e2c | rate_limit | 0.1 | 0.1 | fallback_model |
| opened | INC-f640bc8d | p95_latency | 2838.0384 | 2500.0 | throttle_hops |
| opened | INC-976a087d | error_rate | 0.2 | 0.2 | open_breaker |
| resolved | INC-976a087d | error_rate | 0.2 | 0.2 | open_breaker |
| rca_complete | INC-b5582e2c | rate_limit | 0.1 | 0.1 | fallback_model |
| rca_complete | INC-f640bc8d | p95_latency | 2838.0384 | 2500.0 | throttle_hops |
| rca_complete | INC-976a087d | error_rate | 0.2 | 0.2 | open_breaker |
| opened | INC-10aeed1f | error_rate | 1.0 | 0.2 | open_breaker |
| resolved | INC-10aeed1f | error_rate | 1.0 | 0.2 | open_breaker |
| resolved | INC-f640bc8d | p95_latency | 2838.0384 | 2500.0 | throttle_hops |
| resolved | INC-b5582e2c | rate_limit | 0.1 | 0.1 | fallback_model |

---

# Root Cause Analysis: INC-b5582e2c

*Generated automatically by the RCA agent at 2026-12-18 07:12:57 UTC. Proposed fixes require human review; the agent never applies them.*

## Trigger
- SRE alert: **rate_limit** (value 0.1 vs threshold 0.1)
- Runbook action taken by SRE agent: `fallback_model`

## Evidence (telemetry correlation)
- Failing/slow requests analysed: 12 (baseline: 100)
- Error types: {'cosmos_429': 5}; LLM rate-limited: 0; Cosmos throttled: 5; MCP errors: 0
- Faithfulness failing vs baseline: 1.0 vs 1.0
- Mean hops used failing vs baseline: 2.0 vs 2.0

| Stage | Baseline ms | Failing ms | Delta ms |
|---|---|---|---|
| cache | 21.6 | 7.4 | -14.1 |
| cache_store | 2.6 | 1.0 | -1.6 |
| guard | 0.2 | 0.1 | -0.0 |
| link | 2.6 | 0.4 | -2.2 |
| optimize | 401.2 | 22.0 | -379.3 |
| retrieve | 8.0 | 2802.1 | 2794.1 |
| scrub | 0.3 | 0.2 | -0.1 |
| sre_gate | 1.7 | 5.5 | 3.8 |
| synthesize | 0.1 | 0.1 | -0.0 |
| verify | 0.2 | 0.2 | -0.0 |

## Hypothesis (stage: `retrieve`, confidence: medium)
Graph traversal / Cosmos DB dependency is slow or throttled (RU/s exhaustion, HTTP 429, or hop radius too high).

## Validation
- Method: isolated re-run of stage 'retrieve' x9 on failing queries
- Result: **confirmed**
- Detail: Fault reproduces in isolation: cause is in this stage/dependency.
- Baseline stage latency: 8.0 ms; isolated re-run median: 2805.8 ms; failed runs: 1

## Suggested remediation (for human review)
Raise Cosmos RU/s or enable autoscale; keep SRE hop throttle (max_hops=1) until retrieve latency normalizes; review query plans for hub-node expansion.

## Sample failing queries
- Is there a CYP-mediated interaction between amiodarone and simvastatin? 
- Is there a CYP-mediated interaction between amiodarone and warfarin?
- Is there a CYP-mediated interaction between clarithromycin and simvastatin? 


---

# Root Cause Analysis: INC-f640bc8d

*Generated automatically by the RCA agent at 2026-12-18 07:12:57 UTC. Proposed fixes require human review; the agent never applies them.*

## Trigger
- SRE alert: **p95_latency** (value 2838.0384 vs threshold 2500.0)
- Runbook action taken by SRE agent: `throttle_hops`

## Evidence (telemetry correlation)
- Failing/slow requests analysed: 12 (baseline: 100)
- Error types: {'cosmos_429': 5}; LLM rate-limited: 0; Cosmos throttled: 5; MCP errors: 0
- Faithfulness failing vs baseline: 1.0 vs 1.0
- Mean hops used failing vs baseline: 2.0 vs 2.0

| Stage | Baseline ms | Failing ms | Delta ms |
|---|---|---|---|
| cache | 21.6 | 7.4 | -14.1 |
| cache_store | 2.6 | 1.0 | -1.6 |
| guard | 0.2 | 0.1 | -0.0 |
| link | 2.6 | 0.4 | -2.2 |
| optimize | 401.2 | 22.0 | -379.3 |
| retrieve | 8.0 | 2802.1 | 2794.1 |
| scrub | 0.3 | 0.2 | -0.1 |
| sre_gate | 1.7 | 5.5 | 3.8 |
| synthesize | 0.1 | 0.1 | -0.0 |
| verify | 0.2 | 0.2 | -0.0 |

## Hypothesis (stage: `retrieve`, confidence: medium)
Graph traversal / Cosmos DB dependency is slow or throttled (RU/s exhaustion, HTTP 429, or hop radius too high).

## Validation
- Method: isolated re-run of stage 'retrieve' x9 on failing queries
- Result: **confirmed**
- Detail: Fault reproduces in isolation: cause is in this stage/dependency.
- Baseline stage latency: 8.0 ms; isolated re-run median: 2808.8 ms; failed runs: 4

## Suggested remediation (for human review)
Raise Cosmos RU/s or enable autoscale; keep SRE hop throttle (max_hops=1) until retrieve latency normalizes; review query plans for hub-node expansion.

## Sample failing queries
- Is there a CYP-mediated interaction between amiodarone and simvastatin? 
- Is there a CYP-mediated interaction between amiodarone and warfarin?
- Is there a CYP-mediated interaction between clarithromycin and simvastatin? 


---

# Root Cause Analysis: INC-976a087d

*Generated automatically by the RCA agent at 2026-12-18 07:12:57 UTC. Proposed fixes require human review; the agent never applies them.*

## Trigger
- SRE alert: **error_rate** (value 0.2 vs threshold 0.2)
- Runbook action taken by SRE agent: `open_breaker`

## Evidence (telemetry correlation)
- Failing/slow requests analysed: 16 (baseline: 100)
- Error types: {'cosmos_429': 8}; LLM rate-limited: 0; Cosmos throttled: 8; MCP errors: 0
- Faithfulness failing vs baseline: 1.0 vs 1.0
- Mean hops used failing vs baseline: 2.0 vs 2.0

| Stage | Baseline ms | Failing ms | Delta ms |
|---|---|---|---|
| cache | 14.4 | 7.2 | -7.2 |
| cache_store | 2.9 | 1.0 | -2.0 |
| guard | 0.2 | 0.1 | -0.0 |
| link | 2.3 | 0.4 | -1.9 |
| optimize | 405.2 | 19.6 | -385.6 |
| retrieve | 8.3 | 2802.0 | 2793.7 |
| scrub | 0.2 | 0.2 | -0.0 |
| sre_gate | 1.0 | 4.1 | 3.1 |
| synthesize | 0.1 | 0.1 | -0.0 |
| verify | 0.2 | 0.1 | -0.0 |

## Hypothesis (stage: `retrieve`, confidence: medium)
Graph traversal / Cosmos DB dependency is slow or throttled (RU/s exhaustion, HTTP 429, or hop radius too high).

## Validation
- Method: isolated re-run of stage 'retrieve' x9 on failing queries
- Result: **confirmed**
- Detail: Fault reproduces in isolation: cause is in this stage/dependency.
- Baseline stage latency: 8.3 ms; isolated re-run median: 2807.9 ms; failed runs: 1

## Suggested remediation (for human review)
Raise Cosmos RU/s or enable autoscale; keep SRE hop throttle (max_hops=1) until retrieve latency normalizes; review query plans for hub-node expansion.

## Sample failing queries
- Is there a CYP-mediated interaction between amiodarone and simvastatin? 
- Is there a CYP-mediated interaction between amiodarone and warfarin?
- Is there a CYP-mediated interaction between clarithromycin and simvastatin? 

