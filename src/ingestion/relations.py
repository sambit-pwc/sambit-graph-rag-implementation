"""Shared relation vocabulary: surface phrase <-> edge type, plus edge weights."""
from __future__ import annotations

# edge_type -> (surface phrase used in clinical text, base weight)
RELATIONS: dict[str, tuple[str, float]] = {
    "ADVERSE_INTERACTION": ("has an adverse interaction with", 1.00),
    "CONTRAINDICATED_IN": ("is contraindicated in", 1.00),
    "DOSE_ADJUST_IN": ("requires dose adjustment in", 0.85),
    "INHIBITS": ("inhibits", 0.90),
    "METABOLIZED_BY": ("is metabolized by", 0.80),
    "REQUIRES_PA": ("requires prior authorization under", 0.80),
    "POLICY_REQUIRES": ("mandates documentation of", 0.70),
    "REQUIRES_MONITORING": ("requires monitoring with", 0.60),
    "GOVERNED_BY": ("is governed by", 0.50),
    "TREATS": ("is indicated for", 0.40),
}

PHRASE_TO_RELATION = {p: r for r, (p, _) in RELATIONS.items()}
# longest phrase first so "requires prior authorization under" wins over "requires ..."
PHRASES_BY_LENGTH = sorted(PHRASE_TO_RELATION, key=len, reverse=True)


def base_weight(edge_type: str) -> float:
    return RELATIONS.get(edge_type, ("", 0.3))[1]
