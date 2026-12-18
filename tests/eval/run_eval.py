"""KPI evaluation on the synthetic gold set (data/eval/gold.json). Writes docs/kpi_report.json.
Run: python -m tests.eval.run_eval [--max-hops N]"""
from __future__ import annotations

import argparse
import json
import re
import statistics
import time

import numpy as np

from src.config import HP, ROOT, SETTINGS, update_hyperparameters
from src.graph.workflow import Runtime
from src.indexing.graph_store import edge_id


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--max-hops", type=int, default=HP.max_hops)
    ap.add_argument("--out", default=str(ROOT / "docs" / "kpi_report.json"))
    a = ap.parse_args()
    update_hyperparameters(max_hops=a.max_hops)
    gold = json.loads((ROOT / "data" / "eval" / "gold.json").read_text())
    rt = Runtime()
    rows = []
    for case in gold:
        r = rt.ask(case["question"])
        exp_ids = [edge_id(h, rel, t) for h, rel, t in case["expected_triples"]]
        ctx_ids = {e["edge_id"] for e in r["evidence"]}
        cited = set(re.findall(r"\| (E[0-9a-f]{8})\]", r["answer"]))
        recall = sum(i in ctx_ids for i in exp_ids) / len(exp_ids)
        rows.append({"id": case["id"], "hops": case["hops"], "kind": case["kind"], "recall": recall,
                     "answer_complete": all(i in cited for i in exp_ids), "faithfulness": r["faithfulness"],
                     "reduction_pct": (r["tokens"] or {}).get("reduction_pct"), "latency_ms": r["latency_ms"],
                     "hops_used": r["hops_used"], "n_context_triples": len(ctx_ids), "cache_hit": r["cache_hit"]})
    cached = [rt.ask(c["question"]) for c in gold]          # second pass: semantic-cache hits
    hit_lat = [c["latency_ms"] for c in cached if c["cache_hit"]]
    def avg(xs): return round(float(np.mean(xs)), 4) if xs else None
    mh = [r for r in rows if r["hops"] >= 2]
    rep = {
        "config": {**HP.as_dict(), "n_cases": len(rows), "embedder": "hashing-2048 (offline default)", "llm": "offline deterministic composer" if not SETTINGS.groq_api_key else "groq"},
        "context_recall_at_k": {"all": avg([r["recall"] for r in rows]),
                                "single_hop": avg([r["recall"] for r in rows if r["hops"] == 1]),
                                "multi_hop": avg([r["recall"] for r in mh]), "target": 0.90},
        "faithfulness": {"mean": avg([r["faithfulness"] for r in rows]), "target": 0.95,
                         "note": "offline composer is grounded by construction; LLM path must be re-measured with GROQ_API_KEY"},
        "multi_hop_accuracy": {"2_hop": avg([r["answer_complete"] for r in rows if r["hops"] == 2]),
                               "3_hop": avg([r["answer_complete"] for r in rows if r["hops"] == 3]),
                               "combined": avg([r["answer_complete"] for r in mh]), "target": 0.88},
        "token_optimization": {"mean_reduction_pct_prompt_pruning": avg([r["reduction_pct"] for r in rows]),
                               "mean_reduction_pct_incl_cache_second_pass": avg([r["reduction_pct"] for r in rows] + [100.0] * len(hit_lat)),
                               "target_pct": 40},
        "latency_ms": {"p95_cold_sequential": round(float(np.percentile([r["latency_ms"] for r in rows], 95)), 1),
                       "p95_cache_hit": round(float(np.percentile(hit_lat, 95)), 1) if hit_lat else None,
                       "cache_hits_second_pass": f"{len(hit_lat)}/{len(gold)}", "targets": {"p95_ms": 2500, "cache_hit_ms": 400},
                       "note": "single-client sequential; the 1,000-VU figure comes from tests/load"},
        "cases": rows,
    }
    out = ROOT / "docs" / "kpi_report.json" if a.out == "-" else __import__("pathlib").Path(a.out)
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps(rep, indent=1))
    print(json.dumps({k: v for k, v in rep.items() if k != "cases"}, indent=1))
    for r in rows:
        if r["recall"] < 1 or not r["answer_complete"]:
            print("MISS", r["id"], r["hops"], f"recall={r['recall']:.2f}", "complete" if r["answer_complete"] else "incomplete", "hops_used", r["hops_used"])


if __name__ == "__main__":
    main()
