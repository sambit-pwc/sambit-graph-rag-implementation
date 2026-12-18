"""Token accounting for the three-way optimization (pruning, caching, code graph)."""
from __future__ import annotations

from dataclasses import dataclass, asdict

from src.ingestion.tokenizer import count_tokens


def triple_line(t: dict) -> str:
    return f"[Source: {t['source']} | {t['edge_id']}] {t['head_name']} -{t['relation']}-> {t['tail_name']}"


def context_tokens(triples: list[dict], chunk_texts: list[str] | None = None) -> int:
    return sum(count_tokens(triple_line(t)) for t in triples) + sum(count_tokens(c) for c in (chunk_texts or []))


@dataclass
class TokenReport:
    baseline_tokens: int       # naive GraphRAG: unpruned neighbourhood triples + their parent chunks
    optimized_tokens: int      # pruned, de-duplicated triples only
    cache_hit: bool = False
    reduction_pct: float = 0.0

    def finalize(self) -> "TokenReport":
        # A cache hit bypasses retrieval context + LLM entirely -> 100% prompt-token saving for that call.
        opt = 0 if self.cache_hit else self.optimized_tokens
        self.reduction_pct = round(100.0 * (1 - opt / self.baseline_tokens), 2) if self.baseline_tokens else 0.0
        return self

    def as_dict(self) -> dict:
        return asdict(self)
