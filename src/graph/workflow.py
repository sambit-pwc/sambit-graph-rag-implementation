"""LangGraph StateGraph: SRE gate -> red-team guard -> entity link (MCP) -> semantic cache ->
hybrid retrieve (MCP) <-> coverage loop -> token optimization -> CO-STAR synthesis -> citation
verification -> PHI scrub -> cache store -> asynchronous observability. Cyclic: retrieval
re-expands the hop radius while the retrieved subgraph still has dangling policy/procedure references."""
from __future__ import annotations

import time
import uuid
from typing import TypedDict

from langgraph.graph import END, START, StateGraph

from src.agents import chaos
from src.agents.chaos import ChaosError
from src.agents.observability import get_telemetry
from src.agents.rca import build_rca_graph
from src.agents.red_team import guard as red_team_guard
from src.agents.sre import SREAgent
from src.config import HP, SETTINGS
from src.graph.retrieval import dangling_references, intent_relations, rank_seeds
from src.graph.synthesis import (LLMRateLimited, compose_claims, costar_prompt, format_answer, llm_claims)
from src.ingestion.tokenizer import count_tokens
from src.mcp_servers.gateway import MCPError, MCPGateway
from src.optimization.cache import SemanticCache
from src.optimization.tokens import TokenReport, triple_line
from src.tools.lc_tools import CURRENT_TENANT, get_index, verify_claim
from src.tools.phi import redact


class State(TypedDict, total=False):
    query: str
    tenant: str
    request_id: str
    t0: float
    stage_ms: dict
    gate: dict
    status: str            # running | ok | blocked | degraded | error
    error: str | None
    guard_category: str | None
    linked: list
    seeds: list
    qvec: object
    hops_requested: int
    hops_used: int
    loops: int
    subgraph: dict
    cache_hit: bool
    answer: str
    claims: list
    faithfulness: float | None
    unsupported_removed: int
    tokens: dict
    flags: dict
    mcp_errors: int
    model: str
    entity_meta: list
    rrf: list
    response: dict


def _stage(state: State, name: str, t_start: float) -> dict:
    d = dict(state.get("stage_ms", {}))
    d[name] = round(d.get(name, 0.0) + (time.perf_counter() - t_start) * 1000, 3)
    return d


class Runtime:
    """Wires agents + workflow. One instance per process."""

    def __init__(self, mcp_transport: str | None = None):
        self.telemetry = get_telemetry()
        self.gateway = MCPGateway(mcp_transport)
        self.cache = SemanticCache()
        self.sre = SREAgent(self.telemetry, on_alert=self._on_alert)
        self.telemetry.add_listener(self.sre.record)
        self.rca = build_rca_graph(self.telemetry, self.rerun_stage)
        self.rca_reports: list[dict] = []
        self.graph = self._build()

    # ----------------------------------------------------------------- RCA wiring
    def _on_alert(self, incident: dict):
        time.sleep(0.2)
        self.telemetry.flush(0.5)
        out = self.rca.invoke({"incident": incident})
        incident["rca_report"] = out["report_path"]
        self.rca_reports.append({"incident_id": incident["incident_id"], "path": out["report_path"], "ts": time.time()})
        self.telemetry.record_incident({**incident, "event": "rca_complete"})

    def run_rca(self, trigger: str = "manual") -> dict:
        inc = {"incident_id": f"INC-manual-{uuid.uuid4().hex[:6]}", "ts": time.time(), "trigger": trigger,
               "metric_value": 0, "threshold": 0, "runbook_action": "none (manual RCA request)"}
        out = self.rca.invoke({"incident": inc})
        self.rca_reports.append({"incident_id": inc["incident_id"], "path": out["report_path"], "ts": time.time()})
        return {"incident_id": inc["incident_id"], "report_path": out["report_path"], "report_md": out["report_md"]}

    def rerun_stage(self, stage: str, query: str) -> float:
        ki = get_index(SETTINGS.tenant_id)
        t = time.perf_counter()
        if stage == "retrieve":
            chaos.inject("retrieve")
            seeds, linked, _ = rank_seeds(ki, query)
            self.gateway.call("azure-cosmos-graph", "traverse_subgraph", tenant_id=ki.tenant_id, seeds=seeds,
                              max_hops=min(HP.max_hops, 3), top_k=HP.top_k_edges, linked=linked, query=query)
        elif stage == "synthesize":
            chaos.inject("synthesize")
            seeds, linked, _ = rank_seeds(ki, query)
            sg = self.gateway.call("azure-cosmos-graph", "traverse_subgraph", tenant_id=ki.tenant_id, seeds=seeds,
                                   max_hops=HP.max_hops, top_k=HP.top_k_edges, linked=linked, query=query)
            compose_claims(sg["triples"], linked, query)
        else:
            ki.normalizer.entity_ids(query)
        return (time.perf_counter() - t) * 1000

    # ----------------------------------------------------------------- nodes
    def _build(self):
        rt = self

        def route(nxt: str):
            def fn(s: State):
                return "observe" if s.get("status") in ("blocked", "degraded", "error") or s.get("cache_hit") else nxt
            return fn

        def sre_gate(s: State) -> State:
            t = time.perf_counter()
            gate = rt.sre.gate()
            upd: State = {"gate": gate, "model": gate["model"], "stage_ms": _stage(s, "sre_gate", t)}
            if gate["breaker"] == "open":
                upd["status"] = "degraded"
                upd["answer"] = "Service is in protective mode (circuit breaker open). Please retry shortly."
                upd["error"] = "circuit_open"
            return upd

        def red_team(s: State) -> State:
            t = time.perf_counter()
            v = red_team_guard(s["query"])
            upd: State = {"stage_ms": _stage(s, "guard", t)}
            if v.blocked:
                upd.update(status="blocked", guard_category=v.category, answer=v.message)
            return upd

        def entity_link(s: State) -> State:
            t = time.perf_counter()
            ki = get_index(s["tenant"])
            linked = ki.normalizer.entity_ids(s["query"])
            meta, mcp_err = [], s.get("mcp_errors", 0)
            for m in ki.normalizer.find_mentions(s["query"]):
                try:
                    meta.append(rt.gateway.call("clinical-terminology", "lookup_code", term=m.text))
                except MCPError:
                    mcp_err += 1
            qvec = ki.embedder.embed([s["query"]])[0]
            hops = min(HP.max_hops, s["gate"]["hop_cap"])
            return {"linked": linked, "entity_meta": meta, "qvec": qvec, "hops_requested": hops, "mcp_errors": mcp_err,
                    "stage_ms": _stage(s, "link", t)}

        def cache_lookup(s: State) -> State:
            t = time.perf_counter()
            payload, sim = rt.cache.lookup(s["tenant"], s["qvec"], s["linked"], s["hops_requested"])
            upd: State = {"stage_ms": _stage(s, "cache", t)}
            if payload:
                upd.update(cache_hit=True, status="ok", answer=payload["answer"], claims=payload["claims"],
                           faithfulness=payload["faithfulness"], subgraph=payload["subgraph"], seeds=payload["subgraph"]["seeds"],
                           tokens=TokenReport(payload["tokens"]["baseline_tokens"], payload["tokens"]["optimized_tokens"], True).finalize().as_dict(),
                           hops_used=payload["subgraph"]["hops"])
            return upd

        def retrieve(s: State) -> State:
            t = time.perf_counter()
            ki = get_index(s["tenant"])
            hops = s.get("hops_used") or s["hops_requested"]
            flags = dict(s.get("flags", {}))
            try:
                chaos.inject("retrieve")
                seeds, linked, rrf = rank_seeds(ki, s["query"])
                try:
                    sg = rt.gateway.call("azure-cosmos-graph", "traverse_subgraph", tenant_id=s["tenant"], seeds=seeds,
                                         max_hops=hops, top_k=HP.top_k_edges, linked=linked, query=s["query"])
                except MCPError:
                    # MCP timeout/failure: degrade to direct in-process traversal and record it for SRE/RCA
                    from src.mcp_servers.azure_cosmos_graph import traverse_subgraph
                    sg = traverse_subgraph(s["tenant"], seeds, hops, HP.top_k_edges, linked, s["query"])
                    s = {**s, "mcp_errors": s.get("mcp_errors", 0) + 1}
            except ChaosError as ex:
                if ex.kind == "cosmos_429":
                    flags["cosmos_throttled"] = True
                return {"status": "error", "error": ex.kind, "flags": flags, "stage_ms": _stage(s, "retrieve", t),
                        "answer": "Temporary dependency failure while retrieving evidence.", "mcp_errors": s.get("mcp_errors", 0) + (ex.kind == "mcp_timeout")}
            return {"subgraph": sg, "seeds": sg["seeds"], "rrf": rrf, "hops_used": hops, "flags": flags,
                    "mcp_errors": s.get("mcp_errors", 0), "stage_ms": _stage(s, "retrieve", t)}

        def coverage(s: State) -> State:
            return {}

        def coverage_route(s: State):
            if s.get("status") == "error":
                return "observe"
            hops, cap = s["hops_used"], s["gate"]["hop_cap"]
            if hops < min(3, cap) and s.get("loops", 0) < 2 and "REQUIRES_PA" in intent_relations(s["query"]) \
                    and dangling_references(s["subgraph"]["triples"]):
                return "expand"
            return "optimize"

        def expand(s: State) -> State:
            return {"hops_used": s["hops_used"] + 1, "loops": s.get("loops", 0) + 1}

        def optimize(s: State) -> State:
            t = time.perf_counter()
            ki = get_index(s["tenant"])
            sg = s["subgraph"]
            sys_tokens = count_tokens(costar_prompt(s["tenant"], len(sg["triples"]), sg["hops"]))
            instances = {r["edge_id"]: len(ki.graph.edges[r["edge_id"]].chunk_ids) for r in sg["unpruned"]}
            base = sys_tokens + sum(count_tokens(triple_line(r)) * instances[r["edge_id"]] for r in sg["unpruned"]) \
                + sum(count_tokens(ki.chunks[c].text) for c in sg["baseline_chunk_ids"] if c in ki.chunks)
            opt = sys_tokens + sum(count_tokens(triple_line(r)) for r in sg["triples"])
            return {"tokens": TokenReport(base, opt).finalize().as_dict(), "stage_ms": _stage(s, "optimize", t)}

        def synthesize(s: State) -> State:
            t = time.perf_counter()
            flags = dict(s.get("flags", {}))
            triples = s["subgraph"]["triples"]
            try:
                chaos.inject("synthesize")
                if SETTINGS.groq_api_key:
                    try:
                        claims = llm_claims(s["query"], triples, costar_prompt(s["tenant"], len(triples), s["subgraph"]["hops"]), s["model"])
                    except LLMRateLimited:
                        flags["rate_limited"] = True
                        claims = llm_claims(s["query"], triples, costar_prompt(s["tenant"], len(triples), s["subgraph"]["hops"]), SETTINGS.groq_fallback_model)
                else:
                    claims = compose_claims(triples, s["linked"], s["query"])
            except (ChaosError, LLMRateLimited) as ex:
                kind = getattr(ex, "kind", "llm_429")
                flags["rate_limited"] = kind == "llm_429"
                if s["gate"]["model"] != SETTINGS.groq_model or kind != "llm_429":   # fallback routing active or non-429
                    pass
                if kind == "llm_429":
                    # runbook: fall back to the deterministic composer (smaller "model") instead of failing the request
                    claims = compose_claims(triples, s["linked"], s["query"])
                    return {"claims": claims, "flags": flags, "stage_ms": _stage(s, "synthesize", t), "model": "fallback-composer"}
                return {"status": "error", "error": kind, "flags": flags, "stage_ms": _stage(s, "synthesize", t),
                        "answer": "Temporary dependency failure during synthesis."}
            return {"claims": claims, "flags": flags, "stage_ms": _stage(s, "synthesize", t)}

        def verify(s: State) -> State:
            t = time.perf_counter()
            ki = get_index(s["tenant"])
            ctx = s["subgraph"]["triples"]
            ok = [c for c in s["claims"] if verify_claim(c, ctx, ki.normalizer)["verified"]]
            removed = len(s["claims"]) - len(ok)
            # faithfulness = share of *generated* claims that are fully supported & cited (before removal)
            faith = round(len(ok) / len(s["claims"]), 4) if s["claims"] else 1.0
            return {"claims": ok, "unsupported_removed": removed, "faithfulness": faith,
                    "answer": format_answer(ok, removed), "stage_ms": _stage(s, "verify", t)}

        def phi_scrub(s: State) -> State:
            t = time.perf_counter()
            scrubbed, _ = redact(s["answer"])
            return {"answer": scrubbed, "status": "ok", "stage_ms": _stage(s, "scrub", t)}

        def cache_store(s: State) -> State:
            t = time.perf_counter()
            if s.get("faithfulness", 0) >= 0.95 and s.get("claims") and not s.get("flags", {}).get("rate_limited"):
                rt.cache.store(s["tenant"], s["qvec"], s["linked"], s["hops_requested"],
                               {"answer": s["answer"], "claims": s["claims"], "faithfulness": s["faithfulness"],
                                "subgraph": s["subgraph"], "tokens": s["tokens"]})
            return {"stage_ms": _stage(s, "cache_store", t)}

        def observe(s: State) -> State:
            """Asynchronous post-execution telemetry: enqueue and return immediately."""
            total = (time.perf_counter() - s["t0"]) * 1000
            sg = s.get("subgraph") or {}
            nodes = {x for tr in sg.get("triples", []) for x in (tr["head"], tr["tail"])}
            linked = s.get("linked") or []
            trace = {
                "request_id": s["request_id"], "ts": time.time(), "tenant": s["tenant"],
                "query": redact(s["query"])[0][:300], "status": s.get("status", "ok"), "error": s.get("error"),
                "guard_category": s.get("guard_category"), "cache_hit": bool(s.get("cache_hit")),
                "hops_requested": s.get("hops_requested"), "hops_used": s.get("hops_used"), "loops": s.get("loops", 0),
                "linked": linked, "seeds": s.get("seeds", []), "n_triples": len(sg.get("triples", [])),
                "stage_ms": s.get("stage_ms", {}), "total_ms": round(total, 3), "tokens": s.get("tokens"),
                "faithfulness": s.get("faithfulness"),
                "entity_recall_proxy": round(len(set(linked) & nodes) / len(linked), 4) if linked else None,
                "citations": sum(c.count("[Source:") for c in s.get("claims", [])), "mcp_errors": s.get("mcp_errors", 0),
                "mcp_calls": rt.gateway.calls, "model": s.get("model"), "flags": s.get("flags", {}),
                "sre": {"hop_cap": s["gate"]["hop_cap"], "breaker": s["gate"]["breaker"]} if s.get("gate") else None,
            }
            rt.telemetry.emit(trace)
            return {"response": {
                "request_id": s["request_id"], "status": trace["status"], "answer": s.get("answer", ""),
                "citations_verified": bool(s.get("claims")), "faithfulness": s.get("faithfulness"),
                "hops_used": s.get("hops_used"), "cache_hit": trace["cache_hit"], "tokens": s.get("tokens"),
                "latency_ms": trace["total_ms"], "stage_ms": trace["stage_ms"], "guard_category": s.get("guard_category"),
                "sre": trace["sre"], "evidence": (sg.get("triples") or [])[:60], "entities": s.get("entity_meta", [])}}

        g = StateGraph(State)
        for name, fn in [("sre_gate", sre_gate), ("guard", red_team), ("entity_link", entity_link), ("cache_lookup", cache_lookup),
                         ("retrieve", retrieve), ("coverage", coverage), ("expand", expand), ("optimize", optimize),
                         ("synthesize", synthesize), ("verify", verify), ("phi_scrub", phi_scrub),
                         ("cache_store", cache_store), ("observe", observe)]:
            g.add_node(name, fn)
        g.add_edge(START, "sre_gate")
        g.add_conditional_edges("sre_gate", route("guard"), {"guard": "guard", "observe": "observe"})
        g.add_conditional_edges("guard", route("entity_link"), {"entity_link": "entity_link", "observe": "observe"})
        g.add_edge("entity_link", "cache_lookup")
        g.add_conditional_edges("cache_lookup", route("retrieve"), {"retrieve": "retrieve", "observe": "observe"})
        g.add_edge("retrieve", "coverage")
        g.add_conditional_edges("coverage", coverage_route, {"expand": "expand", "optimize": "optimize", "observe": "observe"})
        g.add_edge("expand", "retrieve")
        g.add_edge("optimize", "synthesize")
        g.add_conditional_edges("synthesize", route("verify"), {"verify": "verify", "observe": "observe"})
        g.add_edge("verify", "phi_scrub")
        g.add_edge("phi_scrub", "cache_store")
        g.add_edge("cache_store", "observe")
        g.add_edge("observe", END)
        return g.compile()

    # ----------------------------------------------------------------- public API
    def ask(self, query: str, tenant: str | None = None) -> dict:
        tenant = tenant or SETTINGS.tenant_id
        tok = CURRENT_TENANT.set(tenant)
        try:
            out = self.graph.invoke({"query": query, "tenant": tenant, "request_id": uuid.uuid4().hex[:12],
                                     "t0": time.perf_counter(), "stage_ms": {}, "status": "running", "loops": 0,
                                     "flags": {}, "mcp_errors": 0}, {"recursion_limit": 40})
            return out["response"]
        finally:
            CURRENT_TENANT.reset(tok)
