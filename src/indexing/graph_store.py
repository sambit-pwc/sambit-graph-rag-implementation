"""Step 5a: adjacency property graph (Entity -> Typed Edge -> Entity)."""
from __future__ import annotations

import zlib
from dataclasses import dataclass, field

import networkx as nx

from src.ingestion.relations import base_weight


def edge_id(head: str, rel: str, tail: str) -> str:
    return "E" + format(zlib.crc32(f"{head}|{rel}|{tail}".encode()), "08x")


@dataclass
class Edge:
    edge_id: str
    head: str
    relation: str
    tail: str
    weight: float
    doc_ids: list[str] = field(default_factory=list)
    chunk_ids: list[str] = field(default_factory=list)

    def as_dict(self) -> dict:
        return self.__dict__.copy()

    @property
    def source(self) -> str:
        return self.doc_ids[0] if self.doc_ids else "unknown"


class PropertyGraph:
    def __init__(self):
        self.g = nx.MultiDiGraph()
        self.edges: dict[str, Edge] = {}

    def add_node(self, node_id: str, **props):
        self.g.add_node(node_id, **props)

    def add_triple(self, head, rel, tail, doc_id, chunk_id):
        eid = edge_id(head, rel, tail)
        e = self.edges.get(eid)
        if e is None:
            e = Edge(eid, head, rel, tail, base_weight(rel))
            self.edges[eid] = e
            self.g.add_edge(head, tail, key=eid, relation=rel)
        if doc_id not in e.doc_ids:
            e.doc_ids.append(doc_id)
        if chunk_id not in e.chunk_ids:
            e.chunk_ids.append(chunk_id)
        # corroboration across independent documents slightly boosts weight
        e.weight = round(base_weight(rel) * (1 + 0.1 * min(len(e.doc_ids) - 1, 3)), 4)

    def incident(self, node_id: str) -> list[Edge]:
        """All edges touching node (either direction)."""
        if node_id not in self.g:
            return []
        out = [self.edges[k] for _, _, k in self.g.out_edges(node_id, keys=True)]
        out += [self.edges[k] for _, _, k in self.g.in_edges(node_id, keys=True)]
        return out

    def centrality(self) -> dict[str, float]:
        return nx.degree_centrality(self.g.to_undirected()) if self.g.number_of_nodes() > 1 else {}

    def communities(self) -> list[set[str]]:
        u = nx.Graph()
        for e in self.edges.values():
            u.add_edge(e.head, e.tail, weight=e.weight)
        if u.number_of_nodes() == 0:
            return []
        return [set(c) for c in nx.community.louvain_communities(u, weight="weight", seed=7)]

    def to_adjacency(self) -> list[dict]:
        """Cosmos-style adjacency documents: one item per node with its out-edges."""
        items = []
        for n, data in self.g.nodes(data=True):
            items.append({"id": n, "props": data,
                          "out": [self.edges[k].as_dict() for _, _, k in self.g.out_edges(n, keys=True)]})
        return items

    @classmethod
    def from_adjacency(cls, items: list[dict]) -> "PropertyGraph":
        pg = cls()
        for it in items:
            pg.add_node(it["id"], **it.get("props", {}))
        for it in items:
            for ed in it["out"]:
                e = Edge(**ed)
                pg.edges[e.edge_id] = e
                pg.g.add_edge(e.head, e.tail, key=e.edge_id, relation=e.relation)
        return pg
