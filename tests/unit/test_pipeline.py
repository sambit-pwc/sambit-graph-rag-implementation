import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

from src.config import HP, SETTINGS
from src.indexing.build import load_index
from src.indexing.graph_store import edge_id
from src.ingestion import chunker, loaders
from src.ingestion.extractor import RuleTripleExtractor
from src.ingestion.normalizer import EntityNormalizer
from src.ingestion.tokenizer import count_tokens
from src.tools.lc_tools import get_index, verify_claim, phi_redaction_scrubber, citation_verifier, multi_hop_subgraph_retriever
from src.tools.phi import redact, contains_phi


@pytest.fixture(scope="module")
def norm():
    return EntityNormalizer.load()


def test_canonical_resolution(norm):
    # brand, generic, RxNorm, ICD-10 and CPT all resolve to one node id
    assert norm.resolve("Eliquis") == norm.resolve("apixaban") == norm.resolve("RxNorm 1364430") == "DRUG:apixaban"
    assert norm.resolve("I48.91") == norm.resolve("AFib") == "COND:I48.91"
    assert norm.resolve("CPT 93000") == norm.resolve("EKG") == "PROC:93000"


def test_chunk_size_overlap_and_tables(norm):
    long = "# T\n## S\n" + " ".join(f"Sentence number {i} mentions warfarin and fluconazole." for i in range(300))
    doc = loaders.Document("d", "t", long, "x")
    chunks = chunker.chunk_document(doc, norm)
    assert len(chunks) > 1
    assert all(c.n_tokens <= HP.chunk_size + 20 for c in chunks)
    # overlap: consecutive chunks share trailing/leading sentence(s)
    tail = chunks[0].text.splitlines()[-1]
    assert tail in chunks[1].text.splitlines()[:6]          # last sentence of chunk 0 re-appears at the head of chunk 1
    table = "# T\n## Dosing\nIntro sentence here.\n| Drug | dose |\n|---|---|\n| metformin | 500 |\n| apixaban | 5 |\nTail sentence."
    ch = chunker.chunk_document(loaders.Document("d2", "t", table, "x"), norm)
    assert any("| metformin | 500 |" in c.text and "| apixaban | 5 |" in c.text for c in ch)   # table never split
    assert all(c.section.endswith("Dosing") for c in ch)
    assert ch[0].entity_ids  # chunk -> entity pointers


def test_triple_extraction_matches_ground_truth(norm):
    import generate_corpus as g
    ex = RuleTripleExtractor(norm)
    got = set()
    for d in loaders.load_corpus(SETTINGS.corpus_dir, "hospital_a"):
        for c in chunker.chunk_document(d, norm):
            got |= {(t.head, t.relation, t.tail) for t in ex.extract(c)}
    assert got == set(g.TRIPLES)


def test_index_and_tenant_isolation():
    a, b = load_index("hospital_a"), load_index("hospital_b")
    assert len(a.graph.edges) == 50 and len(b.graph.edges) == 3
    assert all("local_formulary_addendum" not in e.doc_ids for e in a.graph.edges.values())
    assert a.entity_index.search(a.embedder.embed(["apixaban"])[0], 1)[0][0] == "DRUG:apixaban"


def test_traversal_hops_and_pruning():
    from src.graph.retrieval import traverse
    ki = get_index("hospital_a")
    one = traverse(ki, ["DRUG:amiodarone"], 1, 15)
    three = traverse(ki, ["DRUG:amiodarone"], 3, 15)
    assert max(t["hop"] for t in one.triples) == 1
    assert len(three.triples) > len(one.triples)
    tight = traverse(ki, ["DRUG:amiodarone"], 3, 3)
    assert len(tight.triples) == 3
    assert len({t["edge_id"] for t in three.triples}) == len(three.triples)       # de-duplicated


def test_citation_verifier(norm):
    ki = get_index("hospital_a")
    from src.graph.retrieval import traverse
    ctx = traverse(ki, ["DRUG:fluconazole"], 1, 15).triples
    t = next(x for x in ctx if x["relation"] == "INHIBITS")
    good = f"{t['head_name']} inhibits {t['tail_name']}. [Source: {t['source']} | {t['edge_id']}]"
    assert verify_claim(good, ctx, norm)["verified"]
    assert not verify_claim("fluconazole inhibits CYP3A4.", ctx, norm)["verified"]                       # no citation
    assert not verify_claim(f"warfarin is metabolized by CYP2C9. [Source: x | E00000000]", ctx, norm)["verified"]  # fake edge
    assert not verify_claim(good.replace("inhibits", "inhibits simvastatin and"), ctx, norm)["verified"]  # unsupported entity
    assert citation_verifier.invoke({"claim": good, "subgraph_context": ctx})["verified"]


def test_phi_redaction():
    text = "Patient: John Carter SSN 123-45-6789 phone 555-201-3344 MRN: A1234567 email a.b@x.com DOB: 1961-04-12"
    out, found = redact(text)
    assert not contains_phi(out) and {"SSN", "PHONE", "EMAIL", "MRN"} <= set(found)
    assert "John Carter" not in out
    assert phi_redaction_scrubber.invoke({"text": text}) == out
    assert redact("Warfarin inhibits CYP2C9.")[0] == "Warfarin inhibits CYP2C9."   # no false positives on clinical text


def test_tools_bound():
    r = multi_hop_subgraph_retriever.invoke({"seed_entities": ["Eliquis"], "max_hops": 2})
    assert r["seeds"] == ["DRUG:apixaban"] and r["triples"]


def test_token_counter():
    assert count_tokens("warfarin inhibits CYP2C9") > 3
