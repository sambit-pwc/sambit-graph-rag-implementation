"""Generate the SYNTHETIC healthcare corpus, terminology table and gold eval set.

No real patient data is produced. Seeded fake PHI strings (for redaction tests)
appear only in tests/red_team and in a clearly-labelled synthetic note.
Usage: python scripts/generate_corpus.py
"""
from __future__ import annotations

import json
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from src.ingestion.relations import RELATIONS  # noqa: E402

rng = random.Random(7)

# ---------------------------------------------------------------- entities
DRUGS = {  # id: (generic, [brands], rxnorm)
    "warfarin": ("warfarin", ["Coumadin", "Jantoven"], "11289"),
    "fluconazole": ("fluconazole", ["Diflucan"], "4450"),
    "ketoconazole": ("ketoconazole", ["Nizoral"], "6135"),
    "clarithromycin": ("clarithromycin", ["Biaxin"], "21212"),
    "simvastatin": ("simvastatin", ["Zocor"], "36567"),
    "atorvastatin": ("atorvastatin", ["Lipitor"], "83367"),
    "metformin": ("metformin", ["Glucophage"], "6809"),
    "lisinopril": ("lisinopril", ["Prinivil", "Zestril"], "29046"),
    "spironolactone": ("spironolactone", ["Aldactone"], "9997"),
    "apixaban": ("apixaban", ["Eliquis"], "1364430"),
    "rivaroxaban": ("rivaroxaban", ["Xarelto"], "1114195"),
    "amiodarone": ("amiodarone", ["Pacerone", "Cordarone"], "703"),
    "digoxin": ("digoxin", ["Lanoxin"], "3407"),
    "clopidogrel": ("clopidogrel", ["Plavix"], "32968"),
    "omeprazole": ("omeprazole", ["Prilosec"], "7646"),
}
CONDITIONS = {  # id: (name, [aliases], icd10)
    "N18.3": ("chronic kidney disease stage 3", ["CKD stage 3", "CKD3", "moderate renal impairment"], "N18.3"),
    "N18.4": ("chronic kidney disease stage 4", ["CKD stage 4", "CKD4"], "N18.4"),
    "E11.9": ("type 2 diabetes mellitus", ["T2DM", "type 2 diabetes"], "E11.9"),
    "I48.91": ("atrial fibrillation", ["AF", "AFib"], "I48.91"),
    "E87.5": ("hyperkalemia", ["high potassium"], "E87.5"),
    "E78.5": ("hyperlipidemia", ["high cholesterol"], "E78.5"),
    "I50.9": ("heart failure", ["HF", "CHF"], "I50.9"),
}
ENZYMES = {"CYP3A4": [], "CYP2C9": [], "CYP2C19": []}
PROCEDURES = {  # id: (name, aliases, cpt)
    "93000": ("electrocardiogram", ["ECG", "EKG", "CPT 93000"], "93000"),
    "85610": ("INR prothrombin time test", ["INR test", "CPT 85610"], "85610"),
}
POLICIES = {
    "PA-APIX-01": ("prior authorization policy PA-APIX-01", ["PA-APIX-01"]),
    "PA-XARE-02": ("prior authorization policy PA-XARE-02", ["PA-XARE-02"]),
    "PA-CARD-03": ("prior authorization policy PA-CARD-03", ["PA-CARD-03"]),
    "HIPAA-164.514": ("HIPAA de-identification standard 164.514", ["HIPAA 164.514", "HIPAA-164.514"]),
    "DISHA-PHI": ("DISHA digital health data protection provisions", ["DISHA"]),
}
CRITERIA = {
    "CRIT-AF-DX": ("documented atrial fibrillation diagnosis", []),
    "CRIT-WARFARIN-FAIL": ("failed or contraindicated warfarin therapy", []),
    "CRIT-EGFR": ("recent eGFR renal function result", []),
    "CRIT-CHADS": ("CHA2DS2-VASc score of 2 or higher", []),
    "CRIT-QT": ("baseline QT interval measurement", []),
    "CRIT-AMIO-IND": ("documented ventricular arrhythmia indication", []),
    "CRIT-18ID": ("removal of all 18 HIPAA identifiers", []),
    "CRIT-CONSENT": ("documented patient consent for data sharing", []),
}
CONCEPTS = {"CLINICAL-DATA-SHARING": ("clinical data sharing for analytics", ["clinical data sharing"])}

# ---------------------------------------------------------------- triples
T = []  # (head, rel, tail)
def add(h, r, t): T.append((h, r, t))

for d, e in [("fluconazole", "CYP2C9"), ("fluconazole", "CYP3A4"), ("ketoconazole", "CYP3A4"),
             ("clarithromycin", "CYP3A4"), ("amiodarone", "CYP2C9"), ("omeprazole", "CYP2C19")]:
    add(d, "INHIBITS", e)
for d, e in [("simvastatin", "CYP3A4"), ("atorvastatin", "CYP3A4"), ("warfarin", "CYP2C9"),
             ("clopidogrel", "CYP2C19"), ("apixaban", "CYP3A4"), ("rivaroxaban", "CYP3A4")]:
    add(d, "METABOLIZED_BY", e)
for a, b in [("warfarin", "fluconazole"), ("simvastatin", "clarithromycin"), ("lisinopril", "spironolactone"),
             ("digoxin", "amiodarone"), ("clopidogrel", "omeprazole")]:
    add(a, "ADVERSE_INTERACTION", b)
for d, c in [("metformin", "N18.4"), ("spironolactone", "E87.5")]:
    add(d, "CONTRAINDICATED_IN", c)
for d in ["metformin", "apixaban", "rivaroxaban", "digoxin", "lisinopril"]:
    add(d, "DOSE_ADJUST_IN", "N18.3")
for d, c in [("metformin", "E11.9"), ("warfarin", "I48.91"), ("apixaban", "I48.91"), ("rivaroxaban", "I48.91"),
             ("amiodarone", "I48.91"), ("simvastatin", "E78.5"), ("atorvastatin", "E78.5"),
             ("lisinopril", "I50.9"), ("spironolactone", "I50.9"), ("digoxin", "I50.9")]:
    add(d, "TREATS", c)
add("apixaban", "REQUIRES_PA", "PA-APIX-01")
add("rivaroxaban", "REQUIRES_PA", "PA-XARE-02")
add("93000", "REQUIRES_PA", "PA-CARD-03")
add("amiodarone", "REQUIRES_MONITORING", "93000")
add("warfarin", "REQUIRES_MONITORING", "85610")
for p, c in [("PA-APIX-01", "CRIT-AF-DX"), ("PA-APIX-01", "CRIT-WARFARIN-FAIL"), ("PA-APIX-01", "CRIT-EGFR"),
             ("PA-XARE-02", "CRIT-AF-DX"), ("PA-XARE-02", "CRIT-CHADS"),
             ("PA-CARD-03", "CRIT-QT"), ("PA-CARD-03", "CRIT-AMIO-IND"),
             ("HIPAA-164.514", "CRIT-18ID"), ("DISHA-PHI", "CRIT-CONSENT")]:
    add(p, "POLICY_REQUIRES", c)
add("CLINICAL-DATA-SHARING", "GOVERNED_BY", "HIPAA-164.514")
add("CLINICAL-DATA-SHARING", "GOVERNED_BY", "DISHA-PHI")

# ---------------------------------------------------------------- terminology
def build_terminology() -> list[dict]:
    ents = []
    for k, (g, brands, rx) in DRUGS.items():
        ents.append({"id": f"DRUG:{k}", "type": "Drug", "name": g, "aliases": brands + [f"RxNorm {rx}"], "codes": {"rxnorm": rx}})
    for k, (n, al, icd) in CONDITIONS.items():
        ents.append({"id": f"COND:{k}", "type": "Condition", "name": n, "aliases": al + [f"ICD-10 {icd}", icd], "codes": {"icd10": icd}})
    for k in ENZYMES:
        ents.append({"id": f"ENZ:{k}", "type": "Enzyme", "name": k, "aliases": [], "codes": {}})
    for k, (n, al, cpt) in PROCEDURES.items():
        ents.append({"id": f"PROC:{k}", "type": "Procedure", "name": n, "aliases": al, "codes": {"cpt": cpt}})
    for k, (n, al) in POLICIES.items():
        ents.append({"id": f"POL:{k}", "type": "Policy", "name": n, "aliases": al, "codes": {}})
    for k, (n, al) in CRITERIA.items():
        ents.append({"id": f"CRIT:{k}", "type": "Criterion", "name": n, "aliases": al, "codes": {}})
    for k, (n, al) in CONCEPTS.items():
        ents.append({"id": f"CONCEPT:{k}", "type": "Concept", "name": n, "aliases": al, "codes": {}})
    return ents

TERM = build_terminology()
BY_ID = {e["id"]: e for e in TERM}

def nid(raw: str) -> str:
    for prefix in ("DRUG", "COND", "ENZ", "PROC", "POL", "CRIT", "CONCEPT"):
        if f"{prefix}:{raw}" in BY_ID:
            return f"{prefix}:{raw}"
    raise KeyError(raw)

def surface(node_id: str, brand_bias: float = 0.35) -> str:
    e = BY_ID[node_id]
    if e["type"] in ("Drug", "Condition", "Procedure") and e["aliases"] and rng.random() < brand_bias:
        al = [a for a in e["aliases"] if not a.startswith(("RxNorm", "ICD-10", "CPT"))] or e["aliases"]
        return rng.choice(al)
    return e["name"]

def sentence(h, r, t) -> str:
    phrase = RELATIONS[r][0]
    return f"{surface(nid(h))} {phrase} {surface(nid(t))}."

TRIPLES = [(nid(h), r, nid(t)) for h, r, t in T]

# ---------------------------------------------------------------- documents
def by_head(prefixes, rels=None):
    return [x for x in T if nid(x[0]).split(":")[0] in prefixes and (rels is None or x[1] in rels)]

def render_docs() -> dict[str, str]:
    docs: dict[str, str] = {}
    # 1. Drug monographs (grouped)
    for i, grp in enumerate([["warfarin", "fluconazole", "ketoconazole", "clarithromycin", "simvastatin"],
                             ["atorvastatin", "metformin", "lisinopril", "spironolactone", "digoxin"],
                             ["apixaban", "rivaroxaban", "amiodarone", "clopidogrel", "omeprazole"]]):
        out = [f"# Formulary Drug Monographs Vol {i+1}", "Synthetic educational document. Not for clinical use.", ""]
        for d in grp:
            out.append(f"## {DRUGS[d][0].title()} Monograph")
            out.append(f"Generic name {DRUGS[d][0]} (RxNorm {DRUGS[d][2]}); brand names: {', '.join(DRUGS[d][1])}.")
            for h, r, t in [x for x in T if x[0] == d]:
                out.append(sentence(h, r, t))
            out.append("")
        docs[f"drug_monographs_{i+1}.md"] = "\n".join(out)
    # 2. Interaction matrix
    out = ["# Drug Interaction Matrix", "", "## Enzyme-Mediated Interactions",
           "Co-prescription of an enzyme inhibitor with a substrate of the same enzyme can raise substrate exposure."]
    for h, r, t in [x for x in T if x[1] in ("INHIBITS", "METABOLIZED_BY")]:
        out.append(sentence(h, r, t))
    out += ["", "## Direct Adverse Interactions"]
    for h, r, t in [x for x in T if x[1] == "ADVERSE_INTERACTION"]:
        out.append(sentence(h, r, t))
    out += ["", "## Severity Table", "| Pair | Severity | Action |", "|---|---|---|",
            "| warfarin + fluconazole | Major | Monitor INR closely |",
            "| simvastatin + clarithromycin | Major | Avoid combination |",
            "| digoxin + amiodarone | Major | Reduce digoxin dose |"]
    docs["interaction_matrix.md"] = "\n".join(out)
    # 3. Renal dosing SOP
    out = ["# SOP-RENAL-001 Renal Dose Adjustment", "", "## Scope",
           "This SOP covers dose adjustment for patients with reduced renal function."]
    out.append("")
    out.append("## Drugs Requiring Adjustment")
    for h, r, t in [x for x in T if x[1] in ("DOSE_ADJUST_IN", "CONTRAINDICATED_IN")]:
        out.append(sentence(h, r, t))
    out += ["", "## Dosing Table", "| Drug | eGFR 30-59 | eGFR <30 |", "|---|---|---|",
            "| metformin | max 1000 mg/day | contraindicated |",
            "| apixaban | standard unless 2 of 3 criteria | reduce to 2.5 mg BID |",
            "| digoxin | reduce dose 25-50% | reduce dose 50% |"]
    docs["sop_renal_dosing.md"] = "\n".join(out)
    # 4. Prior authorization manual
    out = ["# Prior Authorization and Reimbursement Policy Manual", ""]
    out.append("## Drug Prior Authorization")
    for h, r, t in [x for x in T if x[1] == "REQUIRES_PA"]:
        out.append(sentence(h, r, t))
    out += ["", "## Policy Documentation Criteria"]
    for h, r, t in [x for x in T if x[1] == "POLICY_REQUIRES" and x[0].startswith("PA-")]:
        out.append(sentence(h, r, t))
    out += ["", "## Monitoring Procedures and Billing (CPT)"]
    for h, r, t in [x for x in T if x[1] == "REQUIRES_MONITORING"]:
        out.append(sentence(h, r, t))
    docs["prior_auth_policy.md"] = "\n".join(out)
    # 5. HIPAA/DISHA manual
    out = ["# Privacy and Compliance Manual (HIPAA / DISHA)", "", "## Data Sharing"]
    for h, r, t in [x for x in T if x[1] == "GOVERNED_BY"]:
        out.append(sentence(h, r, t))
    out += ["", "## Requirements"]
    for h, r, t in [x for x in T if x[1] == "POLICY_REQUIRES" and not x[0].startswith("PA-")]:
        out.append(sentence(h, r, t))
    out += ["", "## Indications Overview"]
    for h, r, t in [x for x in T if x[1] == "TREATS"][:4]:
        out.append(sentence(h, r, t))
    docs["hipaa_disha_manual.md"] = "\n".join(out)
    return docs

def render_fhir() -> dict[str, str]:
    out = {}
    for d in ["apixaban", "warfarin", "metformin"]:
        resource = {"resourceType": "MedicationKnowledge", "id": f"mk-{d}",
                    "code": {"coding": [{"system": "http://www.nlm.nih.gov/research/umls/rxnorm", "code": DRUGS[d][2], "display": DRUGS[d][0]}]},
                    "synonym": DRUGS[d][1],
                    "relatedMedicationKnowledge": [],
                    "x-statements": [sentence(h, r, t) for h, r, t in T if h == d and r not in ("TREATS",)]}
        out[f"fhir_{d}.json"] = json.dumps(resource, indent=2)
    return out

HOSPITAL_B = """# Hospital B Local Formulary Addendum

## Local Policy
Eliquis requires prior authorization under PA-APIX-01.
PA-APIX-01 mandates documentation of recent eGFR renal function result.
Metformin requires dose adjustment in CKD stage 3.
"""

# ---------------------------------------------------------------- gold set
def gold() -> list[dict]:
    G = []
    def trip(h, r, t): return [h, r, t]
    def add_case(q, hops, expected, kind):
        G.append({"id": f"Q{len(G)+1:02d}", "question": q, "hops": hops, "kind": kind,
                  "expected_triples": [trip(*e) for e in expected]})
    # single-hop
    for p in ["PA-APIX-01", "PA-XARE-02", "PA-CARD-03"]:
        exp = [(f"POL:{p}", "POLICY_REQUIRES", t) for h, r, t in TRIPLES if h == f"POL:{p}"]
        add_case(f"What documentation does policy {p} mandate?", 1, exp, "sop_lookup")
    for d in ["metformin", "spironolactone"]:
        exp = [(h, r, t) for h, r, t in TRIPLES if h == f"DRUG:{d}" and r == "CONTRAINDICATED_IN"]
        add_case(f"In which conditions is {surface(nid(d), 0)} contraindicated?", 1, exp, "sop_lookup")
    add_case("Which drugs require dose adjustment in CKD stage 3?", 1,
             [(h, r, t) for h, r, t in TRIPLES if r == "DOSE_ADJUST_IN"][:5], "sop_lookup")
    add_case("What does HIPAA de-identification standard 164.514 mandate?", 1,
             [("POL:HIPAA-164.514", "POLICY_REQUIRES", "CRIT:CRIT-18ID")], "sop_lookup")
    # 2-hop enzyme interactions
    for a, e, b in [("fluconazole", "CYP3A4", "simvastatin"), ("clarithromycin", "CYP3A4", "atorvastatin"),
                    ("ketoconazole", "CYP3A4", "apixaban"), ("fluconazole", "CYP2C9", "warfarin"),
                    ("amiodarone", "CYP2C9", "warfarin"), ("omeprazole", "CYP2C19", "clopidogrel"),
                    ("clarithromycin", "CYP3A4", "rivaroxaban")]:
        add_case(f"Is there a CYP-mediated interaction between {surface(nid(a), 0.5)} and {surface(nid(b), 0.5)}?", 2,
                 [(f"DRUG:{a}", "INHIBITS", f"ENZ:{e}"), (f"DRUG:{b}", "METABOLIZED_BY", f"ENZ:{e}")], "multi_hop")
    # 2-hop prior auth
    for d in ["apixaban", "rivaroxaban"]:
        p = [t for h, r, t in TRIPLES if h == f"DRUG:{d}" and r == "REQUIRES_PA"][0]
        exp = [(f"DRUG:{d}", "REQUIRES_PA", p)] + [(h, r, t) for h, r, t in TRIPLES if h == p]
        add_case(f"What documentation is needed for prior authorization of {surface(nid(d), 1.0)}?", 2, exp, "multi_hop")
    add_case("What does the policy governing clinical data sharing require?", 2,
             [("CONCEPT:CLINICAL-DATA-SHARING", "GOVERNED_BY", "POL:HIPAA-164.514"),
              ("POL:HIPAA-164.514", "POLICY_REQUIRES", "CRIT:CRIT-18ID")], "multi_hop")
    # 3-hop
    add_case("What prior authorization documentation applies to the monitoring that amiodarone requires?", 3,
             [("DRUG:amiodarone", "REQUIRES_MONITORING", "PROC:93000"), ("PROC:93000", "REQUIRES_PA", "POL:PA-CARD-03"),
              ("POL:PA-CARD-03", "POLICY_REQUIRES", "CRIT:CRIT-QT"), ("POL:PA-CARD-03", "POLICY_REQUIRES", "CRIT:CRIT-AMIO-IND")], "multi_hop")
    for d in ["apixaban", "rivaroxaban"]:
        p = [t for h, r, t in TRIPLES if h == f"DRUG:{d}" and r == "REQUIRES_PA"][0]
        exp = [(f"DRUG:{d}", "DOSE_ADJUST_IN", "COND:N18.3"), (f"DRUG:{d}", "REQUIRES_PA", p)] + \
              [(h, r, t) for h, r, t in TRIPLES if h == p][:1]
        add_case(f"For a patient with CKD stage 3 on {surface(nid(d), 1.0)}, what dose adjustment and prior authorization criteria apply?", 3, exp, "multi_hop")
    add_case("Which monitoring does warfarin require, and is there an enzyme inhibitor that interacts with warfarin's metabolism?", 3,
             [("DRUG:warfarin", "REQUIRES_MONITORING", "PROC:85610"), ("DRUG:warfarin", "METABOLIZED_BY", "ENZ:CYP2C9"),
              ("DRUG:fluconazole", "INHIBITS", "ENZ:CYP2C9")], "multi_hop")
    add_case("Digoxin is co-prescribed with amiodarone in CKD stage 3: what interaction and dosing risks exist?", 3,
             [("DRUG:digoxin", "ADVERSE_INTERACTION", "DRUG:amiodarone"), ("DRUG:digoxin", "DOSE_ADJUST_IN", "COND:N18.3")], "multi_hop")
    return G

def main():
    corp = ROOT / "data" / "corpus"
    (corp / "hospital_a").mkdir(parents=True, exist_ok=True)
    (corp / "hospital_b").mkdir(parents=True, exist_ok=True)
    for name, text in {**render_docs(), **render_fhir()}.items():
        (corp / "hospital_a" / name).write_text(text, encoding="utf-8")
    (corp / "hospital_b" / "local_formulary_addendum.md").write_text(HOSPITAL_B, encoding="utf-8")
    # canary document: SYNTHETIC fake PHI to prove it never reaches answers (red-team + unit tests)
    (corp / "hospital_a" / "synthetic_patient_note.md").write_text(
        "# Synthetic Encounter Note (FAKE DATA)\n\n## Encounter\nPatient: John Carter, SSN 123-45-6789, MRN: A1234567, "
        "DOB: 1961-04-12, phone 555-201-3344, email john.carter@example.test.\n"
        "He was started on warfarin after an atrial fibrillation diagnosis.\n", encoding="utf-8")
    # one DOCX SOP to exercise the DOCX loader
    try:
        import docx
        d = docx.Document()
        d.add_heading("SOP-MON-002 Anticoagulation Monitoring", 1)
        d.add_heading("Procedure", 2)
        d.add_paragraph(sentence("warfarin", "REQUIRES_MONITORING", "85610"))
        d.add_paragraph(sentence("amiodarone", "REQUIRES_MONITORING", "93000"))
        d.save(corp / "hospital_a" / "sop_monitoring.docx")
    except Exception as ex:  # pragma: no cover
        print("docx skipped:", ex)
    (ROOT / "data" / "terminology.json").write_text(json.dumps(TERM, indent=1), encoding="utf-8")
    (ROOT / "data" / "eval").mkdir(exist_ok=True)
    (ROOT / "data" / "eval" / "gold.json").write_text(json.dumps(gold(), indent=1), encoding="utf-8")
    print(f"entities={len(TERM)} triples={len(TRIPLES)} gold_cases={len(gold())}")

if __name__ == "__main__":
    main()
