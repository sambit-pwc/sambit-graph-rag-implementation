"""Canonical medical entity resolution: brand / generic / RxNorm / ICD-10 / CPT -> one node id."""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path

from src.config import ROOT


@dataclass(frozen=True)
class Mention:
    node_id: str
    text: str
    start: int
    end: int


class EntityNormalizer:
    def __init__(self, terminology: list[dict]):
        self.entities = {e["id"]: e for e in terminology}
        self._alias: dict[str, str] = {}
        for e in terminology:
            surfaces = {e["name"], *e.get("aliases", [])}
            for code in e.get("codes", {}).values():
                surfaces.update({code})
                if "rxnorm" in e["codes"] and code == e["codes"]["rxnorm"]:
                    surfaces.add(f"RxNorm {code}")
                    surfaces.discard(code)  # bare numbers are too ambiguous
                if "cpt" in e["codes"] and code == e["codes"]["cpt"]:
                    surfaces.add(f"CPT {code}")
            for s in surfaces:
                if s:
                    self._alias[s.lower()] = e["id"]
        keys = sorted(self._alias, key=len, reverse=True)
        self._pattern = re.compile(r"(?<![\w.-])(" + "|".join(re.escape(k) for k in keys) + r")(?![\w-]|\.\d)", re.I)

    @classmethod
    def load(cls, path: Path | None = None) -> "EntityNormalizer":
        path = path or ROOT / "data" / "terminology.json"
        return cls(json.loads(Path(path).read_text(encoding="utf-8")))

    def resolve(self, text: str) -> str | None:
        return self._alias.get(text.strip().lower().rstrip("."))

    def find_mentions(self, text: str) -> list[Mention]:
        return [Mention(self._alias[m.group(1).lower()], m.group(1), m.start(1), m.end(1))
                for m in self._pattern.finditer(text)]

    def entity_ids(self, text: str) -> list[str]:
        seen, out = set(), []
        for m in self.find_mentions(text):
            if m.node_id not in seen:
                seen.add(m.node_id)
                out.append(m.node_id)
        return out

    def describe(self, node_id: str) -> str:
        e = self.entities[node_id]
        parts = [f"{e['name']} ({e['type']})"]
        if e.get("aliases"):
            parts.append("also known as " + ", ".join(e["aliases"]))
        if e.get("codes"):
            parts.append("codes " + ", ".join(f"{k}:{v}" for k, v in e["codes"].items()))
        return "; ".join(parts)
