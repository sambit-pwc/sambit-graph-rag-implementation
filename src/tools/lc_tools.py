"""LangChain typed @tool functions bound to the LangGraph reasoning node."""
from __future__ import annotations

import contextvars
import re
from functools import lru_cache

from langchain_core.tools import tool

from src.config import HP, SETTINGS
from src.indexing.build import KnowledgeIndex, load_index
from src.ingestion.relations import RELATIONS
from src.tools.phi import redact

CURRENT_TENANT: contextvars.ContextVar[str] = contextvars.ContextVar("tenant", default=SETTINGS.tenant_id)


@lru_cache(maxsize=16)
def get_index(tenant: str) -> KnowledgeIndex:
    return load_index(tenant)


@tool
def phi_redaction_scrubber(text: str) -> str:
    """Redact HIPAA/DISHA protected health information (SSN, Aadhaar, phone, email, MRN, DOB, names, addresses) from text."""
    return redact(text)[0]


@tool
def multi_hop_subgraph_retriever(seed_entities: list[str], max_hops: int = 2) -> dict:
    """Traverse the clinical knowledge graph from seed entities (names, brands or codes) up to max_hops (1-3).
    Returns top-K pruned triples with edge ids usable as [Source: doc | edge_id] citations."""
    from src.graph.retrieval import traverse
    ki = get_index(CURRENT_TENANT.get())
    ids = []
    for s in seed_entities:
        nid = s if s in ki.normalizer.entities else ki.normalizer.resolve(s)
        if nid:
            ids.append(nid)
    sg = traverse(ki, ids, max_hops, HP.top_k_edges, linked=ids)
    return {"seeds": sg.seeds, "hops": sg.hops, "triples": sg.triples}


_CITE = re.compile(r"\[Source:\s*([^\]|]+?)\s*\|\s*([^\]]+?)\s*\]")


@tool
def citation_verifier(claim: str, subgraph_context: list[dict]) -> dict:
    """Verify that a claim carries at least one [Source: Doc_ID | Edge_ID] citation, that every cited
    edge exists in the retrieved subgraph, and that every clinical entity named in the claim appears in a cited edge."""
    return verify_claim(claim, subgraph_context, get_index(CURRENT_TENANT.get()).normalizer)


def verify_claim(claim: str, context: list[dict], normalizer) -> dict:
    by_id = {t["edge_id"]: t for t in context}
    cites = _CITE.findall(claim)
    if not cites:
        return {"verified": False, "reason": "no citation", "cited_edges": []}
    cited = []
    for doc, eid in cites:
        t = by_id.get(eid.strip())
        if t is None or (doc.strip() not in t["doc_ids"] and doc.strip() != t["source"]):
            return {"verified": False, "reason": f"citation {doc}|{eid} not in retrieved context", "cited_edges": []}
        cited.append(t)
    allowed = {t["head"] for t in cited} | {t["tail"] for t in cited}
    body = _CITE.sub("", claim)
    mentioned = set(normalizer.entity_ids(body))
    unsupported = sorted(mentioned - allowed)
    if unsupported:
        return {"verified": False, "reason": f"entities not supported by cited edges: {unsupported}", "cited_edges": [t["edge_id"] for t in cited]}
    return {"verified": True, "reason": "ok", "cited_edges": [t["edge_id"] for t in cited]}


TOOLS = [phi_redaction_scrubber, multi_hop_subgraph_retriever, citation_verifier]
