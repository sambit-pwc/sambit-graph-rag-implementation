"""Semantic + subgraph cache on Redis (fakeredis in-process when REDIS_URL is unset).

Safety guard: a cached clinical answer is only served when (a) cosine similarity
>= threshold (0.94) AND (b) the set of linked canonical entities and the hop radius
are identical. Without (b), "fluconazole + simvastatin" could be answered with the
cached result for "fluconazole + atorvastatin".
"""
from __future__ import annotations

import json
import threading
import time

import numpy as np

from src.config import HP, SETTINGS

_FAKE_SERVER = None


def get_redis():
    global _FAKE_SERVER
    if SETTINGS.redis_url:
        import redis
        return redis.Redis.from_url(SETTINGS.redis_url)
    import fakeredis
    if _FAKE_SERVER is None:
        _FAKE_SERVER = fakeredis.FakeServer()
    return fakeredis.FakeRedis(server=_FAKE_SERVER)


class SemanticCache:
    MAX_ENTRIES = 500

    def __init__(self, r=None, ttl_s: int = 3600):
        self.r, self.ttl = r or get_redis(), ttl_s
        self._lock = threading.Lock()
        self._mirror: dict[str, tuple[int, np.ndarray, str, str]] = {}  # tenant -> (ver, matrix, ids, ...)
        self.hits = self.misses = 0
        self._l1: dict[str, tuple[list, int, dict]] = {}   # cache-id -> (entities, hops, payload); avoids Redis+JSON per hit

    def _ver_key(self, tenant): return f"sc:{tenant}:ver"
    def _ids_key(self, tenant): return f"sc:{tenant}:ids"

    def _load(self, tenant: str):
        ver = int(self.r.get(self._ver_key(tenant)) or 0)
        cur = self._mirror.get(tenant)
        if cur and cur[0] == ver:
            return cur
        ids = [i.decode() for i in self.r.lrange(self._ids_key(tenant), 0, -1)]
        vecs, keep = [], []
        for i in ids:
            raw = self.r.hget(f"sc:{tenant}:{i}", "vec")
            if raw is not None:
                vecs.append(np.frombuffer(raw, dtype=np.float32)); keep.append(i)
        mat = np.vstack(vecs) if vecs else np.zeros((0, 1), np.float32)
        self._mirror[tenant] = (ver, mat, keep)
        return self._mirror[tenant]

    def lookup(self, tenant: str, qvec: np.ndarray, entities: list[str], hops: int):
        """Return (payload, similarity) or (None, best_similarity)."""
        with self._lock:
            ver, mat, ids = self._load(tenant)
        if not ids:
            self.misses += 1
            return None, 0.0
        sims = mat @ np.asarray(qvec, dtype=np.float32)
        order = np.argsort(-sims)
        best = float(sims[order[0]])
        for idx in order[:5]:
            if float(sims[idx]) < HP.cache_threshold:
                break
            key = f"sc:{tenant}:{ids[idx]}"
            hit = self._l1.get(key)
            if hit is None:
                h = self.r.hgetall(key)
                if not h:
                    continue
                hit = (json.loads(h[b"entities"]), int(h[b"hops"]), json.loads(h[b"payload"]))
                if len(self._l1) > 2000:
                    self._l1.clear()
                self._l1[key] = hit
            if hit[0] == sorted(entities) and hit[1] == hops:
                self.hits += 1
                return hit[2], float(sims[idx])
        self.misses += 1
        return None, best

    def store(self, tenant: str, qvec: np.ndarray, entities: list[str], hops: int, payload: dict):
        cid = f"{int(time.time()*1000)}-{np.random.randint(1e9)}"
        pipe = self.r.pipeline()
        pipe.hset(f"sc:{tenant}:{cid}", mapping={
            "vec": np.asarray(qvec, dtype=np.float32).tobytes(), "entities": json.dumps(sorted(entities)),
            "hops": hops, "payload": json.dumps(payload)})
        pipe.expire(f"sc:{tenant}:{cid}", self.ttl)
        pipe.rpush(self._ids_key(tenant), cid)
        pipe.ltrim(self._ids_key(tenant), -self.MAX_ENTRIES, -1)
        pipe.incr(self._ver_key(tenant))
        pipe.execute()

    def clear(self, tenant: str | None = None):
        self.r.flushdb()
        self._mirror.clear()
        self._l1.clear()
        self.hits = self.misses = 0

    def stats(self) -> dict:
        tot = self.hits + self.misses
        return {"hits": self.hits, "misses": self.misses, "hit_ratio": round(self.hits / tot, 4) if tot else 0.0}
