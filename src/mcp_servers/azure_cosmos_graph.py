"""MCP server: mcp-azure-cosmos-graph. Subgraph traversal over the tenant-partitioned graph store.
(Local Cosmos-compatible store here; the Gremlin-equivalent plan is returned for audit.)"""
from __future__ import annotations

from src.graph.retrieval import traverse
from src.tools.lc_tools import get_index


def traverse_subgraph(tenant_id: str, seeds: list[str], max_hops: int = 2, top_k: int = 15,
                      linked: list[str] | None = None, query: str = "") -> dict:
    """1-3 hop traversal from seed node ids, pruned to top_k highest-weight triples per seed.
    Always scoped to a single hospital tenant partition."""
    if not tenant_id:
        raise ValueError("tenant_id (partition key) is required")
    ki = get_index(tenant_id)
    seeds = [s for s in seeds if s in ki.graph.g]
    sg = traverse(ki, seeds, max_hops, top_k, linked=linked, query=query)
    return {"plan": f"g.V({seeds}).repeat(both().simplePath()).times({sg.hops}).path().by(valueMap()) /* top {top_k}/seed */",
            "seeds": sg.seeds, "hops": sg.hops, "triples": sg.triples, "unpruned_instances": sg.unpruned_triples,
            "baseline_chunk_ids": sg.baseline_chunk_ids, "unpruned": sg.unpruned}


def build_server():
    from mcp.server.fastmcp import FastMCP
    s = FastMCP("mcp-azure-cosmos-graph")
    s.tool()(traverse_subgraph)
    return s


if __name__ == "__main__":
    build_server().run()
