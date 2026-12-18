"""Central configuration. The 6 spec hyperparameters are exposed here and are
overridable through environment variables (HP_*) or at runtime via /config."""
from __future__ import annotations

import os
import threading
from dataclasses import dataclass, asdict, fields
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _env(name: str, default, cast=str):
    raw = os.environ.get(name)
    return default if raw in (None, "") else cast(raw)


@dataclass
class Hyperparameters:
    # 1. Semantic chunk size & overlap (tokens)
    chunk_size: int = 500
    chunk_overlap: int = 50
    # 2. Graph traversal hop radius (1-3); SRE agent may throttle to 1
    max_hops: int = 2
    # 3. Subgraph pruning: top-K highest-weight triples per seed entity
    top_k_edges: int = 15
    # 4. Hybrid RRF smoothing constant
    rrf_k: int = 60
    # 5. Temperatures
    synthesis_temperature: float = 0.0
    extraction_temperature: float = 0.1
    # 6. Semantic cache cosine threshold
    cache_threshold: float = 0.94

    @classmethod
    def from_env(cls) -> "Hyperparameters":
        hp = cls()
        for f in fields(cls):
            cast = type(getattr(hp, f.name))
            setattr(hp, f.name, _env(f"HP_{f.name.upper()}", getattr(hp, f.name), cast))
        return hp

    def as_dict(self) -> dict:
        return asdict(self)


@dataclass
class Settings:
    tenant_id: str = _env("TENANT_ID", "hospital_a")
    corpus_dir: Path = Path(_env("CORPUS_DIR", str(ROOT / "data" / "corpus")))
    index_dir: Path = Path(_env("INDEX_DIR", str(ROOT / "data" / "index")))
    var_dir: Path = Path(_env("VAR_DIR", str(ROOT / "var")))
    docs_dir: Path = ROOT / "docs"
    groq_api_key: str = _env("GROQ_API_KEY", "")
    groq_model: str = _env("GROQ_MODEL", "llama-3.3-70b-versatile")
    groq_fallback_model: str = _env("GROQ_FALLBACK_MODEL", "llama-3.1-8b-instant")
    redis_url: str = _env("REDIS_URL", "")  # empty -> in-process fakeredis
    mcp_transport: str = _env("MCP_TRANSPORT", "inprocess")  # inprocess | stdio
    embedder: str = _env("EMBEDDER", "hashing")  # hashing | bge
    storage_backend: str = _env("STORAGE_BACKEND", "local")  # local | azure
    enable_chaos: bool = _env("ENABLE_CHAOS", "0") == "1"
    # SRE thresholds
    p95_threshold_ms: float = _env("SRE_P95_MS", 2500.0, float)
    error_rate_threshold: float = _env("SRE_ERROR_RATE", 0.2, float)
    breaker_cooldown_s: float = _env("SRE_BREAKER_COOLDOWN_S", 20.0, float)


_lock = threading.Lock()
SETTINGS = Settings()
HP = Hyperparameters.from_env()


def update_hyperparameters(**kwargs) -> Hyperparameters:
    with _lock:
        for k, v in kwargs.items():
            if not hasattr(HP, k):
                raise KeyError(k)
            setattr(HP, k, type(getattr(HP, k))(v))
    return HP
