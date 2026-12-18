"""Drive a real incident against a running server (single worker, ENABLE_CHAOS=1) and capture the
SRE actions + auto-generated RCA report into docs/RCA_report.md.
Usage: python scripts/incident_demo.py [--base http://localhost:8000]"""
from __future__ import annotations

import argparse
import itertools
import json
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parent.parent
D = ["fluconazole", "ketoconazole", "clarithromycin", "amiodarone", "omeprazole"]
S = ["simvastatin", "atorvastatin", "warfarin", "apixaban", "rivaroxaban", "clopidogrel"]
QUERIES = [f"Is there a CYP-mediated interaction between {a} and {b}?" for a, b in itertools.product(D, S)]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://localhost:8000")
    ap.add_argument("--secs", type=float, default=45)
    a = ap.parse_args()
    c = httpx.Client(base_url=a.base, timeout=30)
    c.post("/admin/cache/clear")
    stop = threading.Event()
    counter = itertools.count()

    def worker():
        cl = httpx.Client(base_url=a.base, timeout=30)
        while not stop.is_set():
            q = QUERIES[next(counter) % len(QUERIES)] + (" " * (next(counter) % 3))   # defeat exact-text reuse
            try:
                cl.post("/query", json={"query": q})
            except Exception:
                pass

    log = []
    def note(msg):
        log.append(f"{time.strftime('%H:%M:%S')} {msg}"); print(log[-1], flush=True)

    def cold_traffic():   # keep the cache cold so requests actually reach the (faulty) graph dependency
        cl = httpx.Client(base_url=a.base, timeout=30)
        while not stop.wait(0.5):
            cl.post("/admin/cache/clear")

    threading.Thread(target=cold_traffic, daemon=True).start()
    with ThreadPoolExecutor(16) as ex:
        for _ in range(16):
            ex.submit(worker)
        note("baseline traffic (16 clients) for 12 s")
        time.sleep(12)
        note(f"baseline metrics: {json.dumps({k: c.get('/metrics').json()['rolling'].get(k) for k in ('p95_ms', 'error_rate', 'n')})}")
        c.post("/admin/chaos", json={"cosmos_latency_ms": 2800, "cosmos_429_rate": 0.25})
        note("FAULT INJECTED: Cosmos latency +2800 ms, 25% HTTP 429 on graph retrieval")
        t0 = time.time()
        seen = set()
        while time.time() - t0 < a.secs:
            st = c.get("/sre/state").json()
            sig = (st["breaker"], st["hop_cap"], st["fallback_model_active"])
            if sig not in seen:
                seen.add(sig)
                note(f"SRE state -> breaker={st['breaker']} hop_cap={st['hop_cap']} fallback_model={st['fallback_model_active']} window={st['window']}")
            time.sleep(1)
        c.post("/admin/chaos", json={"cosmos_latency_ms": 0, "cosmos_429_rate": 0})
        note("FAULT CLEARED; waiting for recovery")
        t1 = time.time()
        while time.time() - t1 < 60:
            st = c.get("/sre/state").json()
            if st["breaker"] == "closed" and st["hop_cap"] == 3 and not st["fallback_model_active"] and not st["open_incidents"]:
                note(f"recovered after {time.time()-t1:.0f}s: breaker closed, hop_cap restored to 3")
                break
            time.sleep(2)
        stop.set()
    time.sleep(2)
    inc = c.get("/incidents").json()
    reports = c.get("/rca/reports").json()
    md = ["# RCA report (incident drill)", "",
          "> **Provenance:** produced by `scripts/incident_demo.py` against the local server with a *synthetic injected fault* "
          "(`ENABLE_CHAOS=1`). It demonstrates the SRE -> RCA pipeline; it is not a production outage.", "",
          "## Timeline", "```", *log, "```", "", "## SRE incident events", "", "| event | incident | trigger | value | threshold | runbook action |", "|---|---|---|---|---|---|"]
    for i in inc:
        md.append(f"| {i['event']} | {i['incident_id']} | {i['trigger']} | {i['metric_value']} | {i['threshold']} | {i['runbook_action']} |")
    for r in reports:
        md += ["", "---", "", c.get(f"/rca/reports/{r['incident_id']}").text]
    (ROOT / "docs" / "RCA_report.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print(f"wrote docs/RCA_report.md ({len(inc)} incident events, {len(reports)} RCA reports)")


if __name__ == "__main__":
    main()
