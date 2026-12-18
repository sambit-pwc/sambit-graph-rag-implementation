"""Step 4: embedding backends.

* BGEEmbedder  - BAAI/bge-base-en-v1.5 via sentence-transformers (optional install).
* HashingEmbedder - deterministic offline word + char-trigram hashing embedder; the
  default so the system runs with no model download. Same interface; swap with
  EMBEDDER=bge.
"""
from __future__ import annotations

import re
import zlib
from functools import lru_cache

import numpy as np

_WORD = re.compile(r"[a-z0-9][a-z0-9.\-]*")


class HashingEmbedder:
    name = "hashing-2048"
    dim = 2048

    def _vec(self, text: str) -> np.ndarray:
        v = np.zeros(self.dim, dtype=np.float32)
        words = _WORD.findall(text.lower())
        for w in words:
            v[zlib.crc32(w.encode()) % self.dim] += 3.0
            padded = f"^{w}$"
            for i in range(len(padded) - 2):
                v[zlib.crc32(padded[i:i + 3].encode()) % self.dim] += 0.5
        n = np.linalg.norm(v)
        return v / n if n else v

    def embed(self, texts: list[str]) -> np.ndarray:
        return np.vstack([self._vec(t) for t in texts]) if texts else np.zeros((0, self.dim), np.float32)


class BGEEmbedder:
    name = "BAAI/bge-base-en-v1.5"
    dim = 768

    def __init__(self):
        from sentence_transformers import SentenceTransformer
        self.model = SentenceTransformer("BAAI/bge-base-en-v1.5")

    def embed(self, texts: list[str]) -> np.ndarray:
        return np.asarray(self.model.encode(texts, normalize_embeddings=True), dtype=np.float32)


@lru_cache(maxsize=2)
def get_embedder(kind: str = "hashing"):
    if kind == "bge":
        try:
            return BGEEmbedder()
        except Exception as ex:  # pragma: no cover
            print(f"[embedder] bge unavailable ({type(ex).__name__}); using hashing")
    return HashingEmbedder()
