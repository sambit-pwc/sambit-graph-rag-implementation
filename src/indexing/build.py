"""Build and load the hybrid property-graph + HNSW knowledge index (steps 1-6)."""
from __future__ import annotations

import json
import time
from dataclasses import dataclass, field

import numpy as np

from src.config import HP, SETTINGS
from src.indexing.embeddings import get_embedder
from src.indexing.graph_store import PropertyGraph
from src.indexing.stores import get_stores
from src.indexing.vector_index import VectorIndex
from src.ingestion.chunker import Chunk, chunk_document
from src.ingestion.extractor import get_extractor
from src.ingestion.loaders import load_corpus
from src.ingestion.normalizer import EntityNormalizer


@dataclass
class KnowledgeIndex:
    tenant_id: str
    normalizer: EntityNormalizer
    graph: PropertyGraph
    chunks: dict[str, Chunk]
    communities: dict[str, dict]            # id -> {"members": [...], "summary": str}
    embedder: object
    entity_index: VectorIndex
    community_index: VectorIndex
    chunk_index: VectorIndex
    entity_chunks: dict[str, list[str]] = field(default_factory=dict)
    centrality: dict[str, float] = field(default_factory=dict)

    def stats(self) -> dict:
        return {"tenant": self.tenant_id, "nodes": self.graph.g.number_of_nodes(),
                "edges": len(self.graph.edges), "chunks": len(self.chunks),
                "communities": len(self.communities), "embedder": self.embedder.name}


def _community_summary(graph: PropertyGraph, members: set[str], norm: EntityNormalizer) -> str:
    names = ", ".join(sorted(norm.entities[m]["name"] for m in members if m in norm.entities))
    rels = sorted({e.relation for e in graph.edges.values() if e.head in members and e.tail in members})
    return f"Community of {len(members)} related clinical entities: {names}. Relation types: {', '.join(rels)}."


def _finish(tenant, norm, graph, chunks, comm, embedder, vecs) -> KnowledgeIndex:
    ent_ids = [n for n in graph.g.nodes if n in norm.entities]
    entity_chunks: dict[str, list[str]] = {}
    for c in chunks.values():
        for eid in c.entity_ids:
            entity_chunks.setdefault(eid, []).append(c.chunk_id)
    return KnowledgeIndex(
        tenant, norm, graph, chunks, comm, embedder,
        VectorIndex(ent_ids, vecs["entity"], "entity"),
        VectorIndex(list(comm), vecs["community"], "community"),
        VectorIndex(list(chunks), vecs["chunk"], "chunk"),
        entity_chunks, graph.centrality())


def build_index(tenant_id: str | None = None, verbose: bool = True) -> KnowledgeIndex:
    t0 = time.time()
    tenant = tenant_id or SETTINGS.tenant_id
    norm = EntityNormalizer.load()
    embedder = get_embedder(SETTINGS.embedder)
    blob, cosmos = get_stores(SETTINGS)

    docs = load_corpus(SETTINGS.corpus_dir, tenant)                       # step 1
    for d in docs:
        blob.put(tenant, f"raw/{d.doc_id}.txt", d.text)
    extractor = get_extractor(norm)
    chunks: dict[str, Chunk] = {}
    graph = PropertyGraph()
    for d in docs:
        for c in chunk_document(d, norm):                                 # step 2/3
            chunks[c.chunk_id] = c
            for t in extractor.extract(c):                                # step 1b
                for n in (t.head, t.tail):
                    graph.add_node(n, name=norm.entities[n]["name"], type=norm.entities[n]["type"])
                graph.add_triple(t.head, t.relation, t.tail, t.doc_id, t.provenance)

    comm = {}
    for i, members in enumerate(graph.communities()):                     # step 4 (level 2)
        comm[f"COMM{i}"] = {"members": sorted(members), "summary": _community_summary(graph, members, norm)}
    ent_ids = list(graph.g.nodes)
    vecs = {                                                              # step 4: 3 levels
        "entity": embedder.embed([norm.describe(n) for n in ent_ids]),
        "community": embedder.embed([c["summary"] for c in comm.values()]),
        "chunk": embedder.embed([c.text for c in chunks.values()]),
    }
    # step 6: persist
    blob.put(tenant, "graph_snapshot.json", json.dumps(graph.to_adjacency()))
    cosmos.replace_partition("graph", tenant, graph.to_adjacency())
    cosmos.replace_partition("chunks", tenant, [{"id": c.chunk_id, **c.__dict__} for c in chunks.values()])
    cosmos.replace_partition("communities", tenant, [{"id": k, **v} for k, v in comm.items()])
    cosmos.replace_partition("vectors", tenant, (
        [{"id": f"entity:{n}", "level": "entity", "ref": n, "vector": v.tolist()} for n, v in zip(ent_ids, vecs["entity"])] +
        [{"id": f"community:{k}", "level": "community", "ref": k, "vector": v.tolist()} for k, v in zip(comm, vecs["community"])] +
        [{"id": f"chunk:{k}", "level": "chunk", "ref": k, "vector": v.tolist()} for k, v in zip(chunks, vecs["chunk"])]))
    ki = _finish(tenant, norm, graph, chunks, comm, embedder,
                 {"entity": vecs["entity"], "community": vecs["community"], "chunk": vecs["chunk"]})
    if verbose:
        print(f"[build] {tenant}: {ki.stats()} in {time.time()-t0:.2f}s")
    return ki


def load_index(tenant_id: str | None = None) -> KnowledgeIndex:
    """Load from the (tenant-partitioned) store; build if missing."""
    tenant = tenant_id or SETTINGS.tenant_id
    _, cosmos = get_stores(SETTINGS)
    adj = cosmos.query_partition("graph", tenant)
    if not adj:
        return build_index(tenant)
    norm = EntityNormalizer.load()
    graph = PropertyGraph.from_adjacency(adj)
    chunks = {c["id"]: Chunk(**{k: v for k, v in c.items() if k in Chunk.__dataclass_fields__})
              for c in cosmos.query_partition("chunks", tenant)}
    comm = {c["id"]: {"members": c["members"], "summary": c["summary"]} for c in cosmos.query_partition("communities", tenant)}
    by_level: dict[str, dict[str, np.ndarray]] = {"entity": {}, "community": {}, "chunk": {}}
    for v in cosmos.query_partition("vectors", tenant):
        by_level[v["level"]][v["ref"]] = np.asarray(v["vector"], dtype=np.float32)
    ent_ids = [n for n in graph.g.nodes if n in norm.entities]
    vecs = {"entity": np.vstack([by_level["entity"][n] for n in ent_ids]),
            "community": np.vstack([by_level["community"][k] for k in comm]) if comm else np.zeros((0, 1), np.float32),
            "chunk": np.vstack([by_level["chunk"][k] for k in chunks])}
    return _finish(tenant, norm, graph, chunks, comm, get_embedder(SETTINGS.embedder), vecs)


if __name__ == "__main__":
    for t in sorted(p.name for p in SETTINGS.corpus_dir.iterdir() if p.is_dir()):
        build_index(t)
