"""CO-STAR system prompt + evidence-grounded synthesis (Groq LLM at T=0.0, or deterministic offline composer)."""
from __future__ import annotations

import re

from src.config import HP, SETTINGS
from src.ingestion.relations import RELATIONS
from src.optimization.tokens import triple_line

COSTAR_TEMPLATE = (
    "C (Context): You are an Enterprise Healthcare Clinical & Regulatory AI Engine serving PwC Healthcare Advisory teams. "
    "Tenant: {tenant}. Retrieved evidence: {n_triples} knowledge-graph triples ({hops}-hop subgraph).\n"
    "O (Objective): Resolve multi-hop clinical protocol, drug safety, and reimbursement queries strictly from verified "
    "Knowledge Graph triples and source chunks provided below.\n"
    "S (Style): Structured, clinical, and audit-ready with inline graph/document citations ([Source: Doc_ID | Node/Edge_ID]). "
    "Every sentence MUST end with at least one citation copied exactly from the evidence.\n"
    "T (Tone): Objective, authoritative, risk-aware, and compliant with medical governance standards.\n"
    "A (Audience): Hospital Chief Medical Officers, Clinical Compliance Auditors, and Healthcare Operations Leads.\n"
    "R (Response): Evidence-grounded synthesis only; enforce PHI redaction and refuse diagnostic or prescription generation. "
    "If the evidence is insufficient, say so; never add facts that are not in the evidence."
)

DISCLAIMER = ("This is an evidence summary from the governed knowledge graph. It is not a diagnosis, prescription or "
              "substitute for clinical judgement.")


def costar_prompt(tenant: str, n_triples: int, hops: int) -> str:
    return COSTAR_TEMPLATE.format(tenant=tenant, n_triples=n_triples, hops=hops)


class LLMRateLimited(Exception):
    kind = "llm_429"


def _cite(t: dict) -> str:
    return f"[Source: {t['source']} | {t['edge_id']}]"


def _phrase(rel: str) -> str:
    return RELATIONS[rel][0]


def compose_claims(triples: list[dict], linked: list[str], query: str = "") -> list[str]:
    """Deterministic multi-hop composer. Every claim carries citations to the exact edges it uses."""
    from src.graph.retrieval import intent_relations
    linked_set = set(linked)
    intent = intent_relations(query)
    want = lambda *rels: not intent or bool(intent & set(rels))   # answer only what the question asks about
    used: set[str] = set()
    claims: list[str] = []
    by_head: dict[tuple[str, str], list[dict]] = {}
    for t in triples:
        by_head.setdefault((t["head"], t["relation"]), []).append(t)
    # 1. enzyme-mediated interaction chains: A -INHIBITS-> E <-METABOLIZED_BY- B
    inh = [t for t in triples if t["relation"] == "INHIBITS"] if want("INHIBITS", "METABOLIZED_BY") else []
    sub = [t for t in triples if t["relation"] == "METABOLIZED_BY"] if want("INHIBITS", "METABOLIZED_BY") else []
    chains = []
    for a in inh:
        for b in sub:
            need = 2 if len(linked_set) >= 2 else 1
            if a["tail"] == b["tail"] and a["head"] != b["head"] and ((a["head"] in linked_set) + (b["head"] in linked_set) >= need or not linked_set):
                both = (a["head"] in linked_set) + (b["head"] in linked_set)
                chains.append((-both, -(a["score"] + b["score"]), a, b))
    for _, _, a, b in sorted(chains, key=lambda x: (x[0], x[1]))[:4]:
        claims.append(f"{a['head_name']} {_phrase('INHIBITS')} {a['tail_name']}, the enzyme that metabolizes {b['head_name']}; "
                      f"co-administration may increase {b['head_name']} exposure and warrants clinical pharmacy review. {_cite(a)} {_cite(b)}")
        used |= {a["edge_id"], b["edge_id"]}
    # 2. reimbursement chains: X -REQUIRES_PA-> P -POLICY_REQUIRES-> criteria, incl. via monitoring procedures
    def pa_chain(head_t: dict | None, pa: dict):
        crit = by_head.get((pa["tail"], "POLICY_REQUIRES"), [])
        if not crit:
            return None
        names = "; ".join(c["tail_name"] for c in crit)
        cites = " ".join(_cite(c) for c in ([head_t] if head_t else []) + [pa] + crit)
        lead = f"{head_t['head_name']} {_phrase(head_t['relation'])} {head_t['tail_name']}, which " if head_t else f"{pa['head_name']} "
        used.update(c["edge_id"] for c in crit); used.add(pa["edge_id"])
        if head_t: used.add(head_t["edge_id"])
        verb = _phrase("REQUIRES_PA") if not head_t else "requires prior authorization under"
        return f"{lead}{verb} {pa['tail_name']}, which {_phrase('POLICY_REQUIRES')}: {names}. {cites}"
    for pa in [t for t in triples if t["relation"] == "REQUIRES_PA"] if want("REQUIRES_PA", "POLICY_REQUIRES") else []:
        mons = [m for m in triples if m["relation"] == "REQUIRES_MONITORING" and m["tail"] == pa["head"]]
        if mons:
            for m in mons:
                c = pa_chain(m, pa)
                if c: claims.append(c)
        if pa["head"] in linked_set or not mons:
            c = pa_chain(None, pa)
            if c: claims.append(c)
    # 3. governance chains
    for gv in [t for t in triples if t["relation"] == "GOVERNED_BY"] if want("GOVERNED_BY", "POLICY_REQUIRES") else []:
        crit = by_head.get((gv["tail"], "POLICY_REQUIRES"), [])
        if crit:
            claims.append(f"{gv['head_name']} {_phrase('GOVERNED_BY')} {gv['tail_name']}, which {_phrase('POLICY_REQUIRES')}: "
                          f"{'; '.join(c['tail_name'] for c in crit)}. {_cite(gv)} {' '.join(_cite(c) for c in crit)}")
            used |= {gv["edge_id"], *[c["edge_id"] for c in crit]}
    # 4. direct single-edge findings (most relevant first)
    direct = [t for t in triples if t["edge_id"] not in used and (not linked_set or t["head"] in linked_set or t["tail"] in linked_set)
              and (not intent or t["relation"] in intent)]
    for t in direct[:8]:
        claims.append(f"{t['head_name']} {_phrase(t['relation'])} {t['tail_name']}. {_cite(t)}")
    return claims


def format_answer(claims: list[str], refused_unsupported: int = 0) -> str:
    if not claims:
        return ("Insufficient verified evidence in the knowledge graph to answer this query. "
                "No unsupported clinical claims were generated.\n\n" + DISCLAIMER)
    body = "\n".join(f"- {c}" for c in claims)
    note = f"\n\n({refused_unsupported} unsupported statement(s) were removed by the citation verifier.)" if refused_unsupported else ""
    return f"**Evidence-grounded findings**\n{body}{note}\n\n{DISCLAIMER}"


def llm_claims(question: str, triples: list[dict], system_prompt: str, model: str) -> list[str]:  # pragma: no cover - needs Groq
    from langchain_groq import ChatGroq
    ctx = "\n".join(triple_line(t) for t in triples)
    llm = ChatGroq(model=model, temperature=HP.synthesis_temperature, api_key=SETTINGS.groq_api_key, max_retries=0)
    try:
        out = llm.invoke([("system", system_prompt), ("human", f"EVIDENCE:\n{ctx}\n\nQUESTION: {question}\nAnswer as bullet points, one cited claim per line.")]).content
    except Exception as ex:
        if "429" in str(ex) or "rate" in str(ex).lower():
            raise LLMRateLimited(str(ex)) from ex
        raise
    return [re.sub(r"^[-*\d.\s]+", "", l).strip() for l in out.splitlines() if l.strip() and "[Source:" in l]
