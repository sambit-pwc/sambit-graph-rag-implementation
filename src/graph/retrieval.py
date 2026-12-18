"""Hybrid retrieval: dense entry-point lookup fused (RRF) with graph centrality,
then deterministic 1-3 hop traversal and top-K pruning per seed entity."""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from src.config import HP
from src.indexing.build import KnowledgeIndex
from src.ingestion.relations import RELATIONS

_INTENTS = {
    "reimbursement": (re.compile(r"prior auth|authori[sz]ation|document|criteria|polic|reimburs|billing|cpt|coverage", re.I),
                      {"REQUIRES_PA", "POLICY_REQUIRES", "REQUIRES_MONITORING", "GOVERNED_BY"}),
    "interaction": (re.compile(r"interact|co-?prescri|together|combin|cyp|enzyme|inhibit|metaboli", re.I),
                    {"INHIBITS", "METABOLIZED_BY", "ADVERSE_INTERACTION"}),
    "monitoring": (re.compile(r"monitor|\binr\b|ecg|electrocardiogram|lab test", re.I), {"REQUIRES_MONITORING"}),
    "dosing": (re.compile(r"dos(e|ing)|renal|kidney|ckd|egfr|contraindicat", re.I),
               {"DOSE_ADJUST_IN", "CONTRAINDICATED_IN"}),
}


def intent_relations(query: str) -> set[str]:
    out: set[str] = set()
    for pat, rels in _INTENTS.values():
        if pat.search(query):
            out |= rels
    return out


@dataclass
class Subgraph:
    seeds: list[str]
    hops: int
    triples: list[dict]                 # pruned + de-duplicated, best first
    unpruned_triples: int = 0           # triple-instances before pruning/dedup (for token accounting)
    baseline_chunk_ids: list[str] = field(default_factory=list)
    unpruned: list[dict] = field(default_factory=list)


def rank_seeds(ki: KnowledgeIndex, query: str, max_seeds: int = 6) -> tuple[list[str], list[str], list[dict]]:
    """Returns (seeds, linked_entities, rrf_debug). RRF over dense rank and graph-centrality rank."""
    linked = ki.normalizer.entity_ids(query)
    qvec = ki.embedder.embed([query])[0]
    dense = ki.entity_index.search(qvec, 8)
    dense_rank = {n: r for r, (n, _) in enumerate(dense, 1)}
    cent_order = sorted((n for n, _ in dense), key=lambda n: -ki.centrality.get(n, 0.0))
    cent_rank = {n: r for r, n in enumerate(cent_order, 1)}
    sim = dict(dense)
    k = HP.rrf_k
    fused = sorted(((n, 1 / (k + dense_rank[n]) + 1 / (k + cent_rank[n])) for n in dense_rank), key=lambda x: -x[1])
    seeds = list(linked)
    extra = 0 if len(linked) >= 2 else (1 if linked else 2)
    for n, _ in fused:
        if extra and n not in seeds and sim[n] >= 0.30:
            seeds.append(n); extra -= 1
    debug = [{"entity": n, "rrf": round(s, 5), "dense_sim": round(sim[n], 3)} for n, s in fused[:5]]
    return seeds[:max_seeds], linked, debug


def traverse(ki: KnowledgeIndex, seeds: list[str], max_hops: int, top_k: int | None = None,
             linked: list[str] | None = None, query: str = "") -> Subgraph:
    top_k = top_k or HP.top_k_edges
    max_hops = max(1, min(3, max_hops))
    linked_set = set(linked or [])
    boost_rels = intent_relations(query)
    g = ki.graph
    reach: dict[str, dict[str, int]] = {}
    found: dict[str, dict[str, int]] = {}       # seed -> edge_id -> hop
    for s in seeds:
        dist = {s: 0}
        frontier = [s]
        found[s] = {}
        for hop in range(1, max_hops + 1):
            nxt = []
            for node in frontier:
                for e in g.incident(node):
                    found[s].setdefault(e.edge_id, hop)
                    other = e.tail if e.head == node else e.head
                    if other not in dist:
                        dist[other] = hop
                        nxt.append(other)
            frontier = nxt
        reach[s] = dist
    reach_count: dict[str, int] = {}
    for dist in reach.values():
        for n in dist:
            reach_count[n] = reach_count.get(n, 0) + 1

    def score(e, hop: int) -> float:
        s = e.weight * (0.8 ** (hop - 1))
        if e.head in linked_set or e.tail in linked_set:
            s *= 1.2
        if reach_count.get(e.head, 0) >= 2 and reach_count.get(e.tail, 0) >= 2:
            s *= 1.5   # lies on a path connecting several seeds
        if e.relation in boost_rels:
            s *= 1.3
            if e.relation == "POLICY_REQUIRES" and "REQUIRES_PA" in boost_rels:
                s *= 1.5   # criteria edges are the terminal evidence of a reimbursement question
        return s

    kept: dict[str, dict] = {}
    unpruned_instances = 0
    all_edges: dict[str, dict] = {}
    base_chunks: list[str] = []
    for s in seeds:
        scored = []
        for eid, hop in found[s].items():
            e = g.edges[eid]
            sc = score(e, hop)
            scored.append((sc, eid, hop))
            unpruned_instances += len(e.chunk_ids)
            for cid in e.chunk_ids:
                if cid not in base_chunks:
                    base_chunks.append(cid)
            all_edges.setdefault(eid, _row(ki, e, sc, hop))
        scored.sort(key=lambda x: -x[0])
        for sc, eid, hop in scored[:top_k]:
            row = _row(ki, g.edges[eid], sc, hop)
            if eid not in kept or row["score"] > kept[eid]["score"]:
                kept[eid] = row
    triples = sorted(kept.values(), key=lambda r: -r["score"])
    return Subgraph(list(seeds), max_hops, triples, unpruned_instances, base_chunks, list(all_edges.values()))


def _row(ki: KnowledgeIndex, e, score: float, hop: int) -> dict:
    n = ki.normalizer.entities
    return {"edge_id": e.edge_id, "head": e.head, "relation": e.relation, "tail": e.tail,
            "head_name": n[e.head]["name"], "tail_name": n[e.tail]["name"], "weight": e.weight,
            "score": round(score, 4), "hop": hop, "source": e.source, "doc_ids": e.doc_ids}


def dangling_references(triples: list[dict]) -> list[str]:
    """Policies/procedures referenced by retrieved edges whose own requirements were not retrieved."""
    have_heads = {(t["head"], t["relation"]) for t in triples}
    out = []
    for t in triples:
        if t["relation"] == "REQUIRES_PA" and (t["tail"], "POLICY_REQUIRES") not in have_heads:
            out.append(t["tail"])
        if t["relation"] == "REQUIRES_MONITORING" and (t["tail"], "REQUIRES_PA") not in have_heads \
                and (t["tail"], "POLICY_REQUIRES") not in have_heads:
            out.append(t["tail"])
        if t["relation"] == "GOVERNED_BY" and (t["tail"], "POLICY_REQUIRES") not in have_heads:
            out.append(t["tail"])
    return sorted(set(out))
