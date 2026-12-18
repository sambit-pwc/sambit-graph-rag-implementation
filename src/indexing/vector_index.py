"""Step 5b: HNSW vector index (hnswlib, cosine)."""
from __future__ import annotations

import hnswlib
import numpy as np


class VectorIndex:
    def __init__(self, ids: list[str], vectors: np.ndarray, level: str, m: int = 16, ef: int = 100):
        self.level, self.ids = level, list(ids)
        self.vectors = np.asarray(vectors, dtype=np.float32)
        n = len(self.ids)
        self.index = hnswlib.Index(space="cosine", dim=self.vectors.shape[1] if n else 1)
        if n:
            self.index.init_index(max_elements=n, ef_construction=ef, M=m, random_seed=7)
            self.index.add_items(self.vectors, np.arange(n))
            self.index.set_ef(max(ef, 50))

    def search(self, qvec: np.ndarray, k: int = 5) -> list[tuple[str, float]]:
        if not self.ids:
            return []
        k = min(k, len(self.ids))
        labels, dists = self.index.knn_query(np.asarray(qvec, dtype=np.float32).reshape(1, -1), k=k)
        return [(self.ids[int(i)], float(1.0 - d)) for i, d in zip(labels[0], dists[0])]
