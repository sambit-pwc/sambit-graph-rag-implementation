"""FastAPI service: query API, config, observability/SRE/RCA endpoints, graph + DAG data, and the web UI."""
from __future__ import annotations

import threading
import time
from pathlib import Path

from fastapi import FastAPI, Header, HTTPException
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from src.agents import chaos
from src.config import HP, SETTINGS, update_hyperparameters
from src.graph.workflow import Runtime
from src.tools.lc_tools import get_index

UI_DIR = Path(__file__).resolve().parent.parent / "ui"
_rt: Runtime | None = None


def runtime() -> Runtime:
    assert _rt is not None
    return _rt


def _tenants() -> list[str]:
    return sorted(p.name for p in SETTINGS.corpus_dir.iterdir() if p.is_dir())


def lifespan_factory():
    from contextlib import asynccontextmanager

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        global _rt
        _rt = Runtime()
        for t in _tenants():
            get_index(t)                       # warm indexes
        stop = threading.Event()

        def tick():
            while not stop.wait(2.0):
                _rt.sre.tick()
        threading.Thread(target=tick, daemon=True, name="sre-tick").start()
        yield
        stop.set()
    return lifespan


app = FastAPI(title="Healthcare Graph RAG", version="1.0.0", lifespan=lifespan_factory())


class QueryIn(BaseModel):
    query: str = Field(min_length=1, max_length=2000)
    tenant_id: str | None = None


@app.middleware("http")
async def sre_latency(request, call_next):
    t = time.perf_counter()
    resp = await call_next(request)
    if request.url.path == "/query" and _rt is not None:
        _rt.sre.record_http((time.perf_counter() - t) * 1000, resp.status_code)
    return resp


@app.get("/health")
def health():
    st = runtime().sre.state()
    return {"status": "ok" if st["breaker"] != "open" else "degraded", "breaker": st["breaker"], "tenants": _tenants(),
            "mcp_transport": runtime().gateway.transport, "llm": "groq" if SETTINGS.groq_api_key else "offline-composer"}


@app.post("/query")
def query(body: QueryIn, x_tenant_id: str | None = Header(default=None)):
    tenant = x_tenant_id or body.tenant_id or SETTINGS.tenant_id
    if tenant not in _tenants():
        raise HTTPException(404, f"unknown tenant {tenant!r}")
    r = runtime().ask(body.query, tenant)
    code = 503 if r["status"] == "degraded" else 500 if r["status"] == "error" else 200
    return JSONResponse(r, status_code=code)


@app.get("/config")
def get_config():
    return {"hyperparameters": HP.as_dict(), "settings": {"tenant_id": SETTINGS.tenant_id, "embedder": SETTINGS.embedder,
            "mcp_transport": SETTINGS.mcp_transport, "chaos_enabled": SETTINGS.enable_chaos,
            "p95_threshold_ms": SETTINGS.p95_threshold_ms}}


@app.put("/config")
def put_config(values: dict):
    try:
        update_hyperparameters(**values)
    except (KeyError, ValueError) as ex:
        raise HTTPException(400, str(ex))
    if not 1 <= HP.max_hops <= 3:
        raise HTTPException(400, "max_hops must be 1..3")
    return HP.as_dict()


@app.get("/metrics")
def metrics():
    rt = runtime()
    return {"rolling": rt.telemetry.metrics(), "cache": rt.cache.stats(), "sre": rt.sre.state(),
            "kpi_targets": {"p95_ms": 2500, "faithfulness": 0.95, "token_reduction_pct": 40, "cache_hit_p95_ms": 400}}


@app.get("/sre/state")
def sre_state():
    return runtime().sre.state()


@app.get("/incidents")
def incidents(limit: int = 50):
    return runtime().telemetry.incidents[-limit:]


@app.get("/traces")
def traces(limit: int = 50):
    return runtime().telemetry.recent(limit)


@app.get("/rca/reports")
def rca_reports():
    return runtime().rca_reports


@app.get("/rca/reports/{incident_id}", response_class=PlainTextResponse)
def rca_report(incident_id: str):
    for r in runtime().rca_reports:
        if r["incident_id"] == incident_id:
            return Path(r["path"]).read_text(encoding="utf-8")
    raise HTTPException(404, "no such report")


@app.post("/rca/run")
def rca_run():
    return runtime().run_rca()


@app.get("/graph")
def graph(tenant_id: str | None = None):
    t = tenant_id or SETTINGS.tenant_id
    if t not in _tenants():
        raise HTTPException(404, "unknown tenant")
    ki = get_index(t)
    return {"nodes": [{"id": n, "name": d.get("name", n), "type": d.get("type", "?")} for n, d in ki.graph.g.nodes(data=True)],
            "links": [{"source": e.head, "target": e.tail, "relation": e.relation, "weight": e.weight, "edge_id": e.edge_id} for e in ki.graph.edges.values()]}


@app.get("/dag", response_class=PlainTextResponse)
def dag(which: str = "main"):
    g = runtime().graph if which == "main" else runtime().rca
    return g.get_graph().draw_mermaid()


@app.post("/admin/chaos")
def admin_chaos(values: dict):
    if not SETTINGS.enable_chaos:
        raise HTTPException(403, "chaos disabled (set ENABLE_CHAOS=1)")
    return chaos.set_chaos(**values)


@app.post("/admin/cache/clear")
def clear_cache():
    runtime().cache.clear()
    return {"cleared": True}


app.mount("/static", StaticFiles(directory=UI_DIR), name="static")


@app.get("/")
def index():
    return FileResponse(UI_DIR / "index.html")
