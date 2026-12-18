"""MCP server: mcp-clinical-terminology (ICD-10 / RxNorm / CPT code + brand/generic lookup)."""
from __future__ import annotations

from functools import lru_cache

from src.ingestion.normalizer import EntityNormalizer


@lru_cache(maxsize=1)
def _norm() -> EntityNormalizer:
    return EntityNormalizer.load()


def lookup_code(term: str) -> dict:
    """Resolve a brand name, generic name, RxNorm/ICD-10/CPT code or alias to a canonical node."""
    n = _norm()
    nid = n.resolve(term)
    if nid is None:
        ids = n.entity_ids(term)
        nid = ids[0] if ids else None
    if nid is None:
        return {"found": False, "term": term}
    e = n.entities[nid]
    return {"found": True, "term": term, "node_id": nid, "type": e["type"], "canonical_name": e["name"],
            "aliases": e.get("aliases", []), "codes": e.get("codes", {})}


def build_server():
    from mcp.server.fastmcp import FastMCP
    s = FastMCP("mcp-clinical-terminology")
    s.tool()(lookup_code)
    return s


if __name__ == "__main__":
    build_server().run()
