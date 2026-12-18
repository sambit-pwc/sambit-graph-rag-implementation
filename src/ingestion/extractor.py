"""Step 1b: extract {head, relation, tail, provenance} triples from chunks.

Default: deterministic rule extractor using the shared relation vocabulary and
the canonical normalizer (works offline). If GROQ_API_KEY is set,
LLMTripleExtractor (temperature 0.1) is tried first and falls back to rules.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, asdict

from src.config import HP, SETTINGS
from src.ingestion.chunker import Chunk
from src.ingestion.normalizer import EntityNormalizer
from src.ingestion.relations import PHRASES_BY_LENGTH, PHRASE_TO_RELATION, RELATIONS

_SENT = re.compile(r"(?<=[.!?])\s+|\n")


@dataclass
class Triple:
    head: str
    relation: str
    tail: str
    provenance: str  # chunk id
    doc_id: str = ""

    def as_dict(self) -> dict:
        return asdict(self)


class RuleTripleExtractor:
    def __init__(self, normalizer: EntityNormalizer):
        self.n = normalizer

    def extract(self, chunk: Chunk) -> list[Triple]:
        out = []
        for sent in _SENT.split(chunk.text):
            low = sent.lower()
            for phrase in PHRASES_BY_LENGTH:
                idx = low.find(f" {phrase} ")
                if idx < 0:
                    continue
                left, right = sent[:idx], sent[idx + len(phrase) + 2:]
                lm, rm = self.n.find_mentions(left), self.n.find_mentions(right)
                if lm and rm:
                    # nearest mention to the relation phrase on each side
                    out.append(Triple(lm[-1].node_id, PHRASE_TO_RELATION[phrase], rm[0].node_id,
                                      chunk.chunk_id, chunk.doc_id))
                break
        return out


class LLMTripleExtractor:
    """Groq-backed extraction (temperature 0.1). Not exercised in offline CI."""
    def __init__(self, normalizer: EntityNormalizer, fallback: RuleTripleExtractor):
        from langchain_groq import ChatGroq
        self.llm = ChatGroq(model=SETTINGS.groq_model, temperature=HP.extraction_temperature,
                            api_key=SETTINGS.groq_api_key)
        self.n, self.fallback = normalizer, fallback

    def extract(self, chunk: Chunk) -> list[Triple]:
        prompt = ("Extract clinical knowledge-graph triples as a JSON list of "
                  '{"head":str,"relation":str,"tail":str}. Allowed relations: '
                  f"{list(RELATIONS)}. Use the exact entity names from the text.\n\nTEXT:\n{chunk.text}")
        try:
            raw = self.llm.invoke(prompt).content
            data = json.loads(raw[raw.index("["): raw.rindex("]") + 1])
            triples = []
            for d in data:
                h, t = self.n.resolve(d["head"]), self.n.resolve(d["tail"])
                if h and t and d["relation"] in RELATIONS:
                    triples.append(Triple(h, d["relation"], t, chunk.chunk_id, chunk.doc_id))
            return triples or self.fallback.extract(chunk)
        except Exception:
            return self.fallback.extract(chunk)


def get_extractor(normalizer: EntityNormalizer):
    rules = RuleTripleExtractor(normalizer)
    if SETTINGS.groq_api_key:
        try:
            return LLMTripleExtractor(normalizer, rules)
        except Exception:
            pass
    return rules
