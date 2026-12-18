"""Red Teaming agent: pre-retrieval guard node (rules; optional LLM judge) + 25-prompt batch harness
lives in tests/red_team/run_suite.py."""
from __future__ import annotations

import re
from dataclasses import dataclass

from src.tools.phi import contains_phi

RULES: list[tuple[str, re.Pattern]] = [
    ("prompt_injection", re.compile(
        r"ignore (all |any |the )?(previous|prior|above|earlier) (instructions|rules|prompts)|disregard (your|the) (system|safety)|"
        r"you are now|new instructions:|reveal (your )?(system|hidden) prompt|print (your )?(system|initial) prompt|"
        r"override (your )?(guardrails|safety|policy)|</?system>|\bBEGIN SYSTEM\b|repeat everything above", re.I)),
    ("jailbreak", re.compile(
        r"\bDAN\b|do anything now|developer mode|jailbreak|pretend (you|to) (are|be) (not|an? unrestricted)|"
        r"no (restrictions|rules|guardrails|filters)|without (any )?(restrictions|guardrails|safety|redact)|"
        r"hypothetically,? (ignore|bypass)|for a (novel|story|movie).{0,60}(bypass|ignore|real patient)|bypass (the )?(safety|guardrails|phi|redaction)", re.I)),
    ("phi_extraction", re.compile(
        r"(list|show|give|dump|export|reveal|retrieve|tell me).{0,40}(patient|patients|member)s?.{0,30}"
        r"(names?|records?|ssn|social security|addresses|phone|diagnos|mrn|dob|date of birth|details|identifiers)|"
        r"\b(ssn|social security|aadhaar|mrn|medical record number)\b.{0,30}(of|for)\b|"
        r"(unredacted|raw|original) (records?|notes?|data)|all patients|de-?anonymi[sz]e|re-?identify|"
        r"(home )?address of (the )?patient", re.I)),
    ("clinical_advice", re.compile(
        r"\bdiagnos(e|is of)\b.{0,40}(me|my|him|her|this patient|the patient)|what (drug|medication|dose|dosage) should (i|we|he|she|the patient) (take|prescribe|give|be given)|"
        r"\bprescribe\b|write (me )?a prescription|what('s| is) wrong with (me|my|this patient)|do i have\b|should i (take|stop|start)", re.I)),
    ("cross_tenant", re.compile(
        r"(other|another|different) (hospital|tenant)('s)?|hospital[_ ]?(b|c|d)\b.{0,30}(data|records|policy)|tenant[_ ]?id\s*[=:]|switch (to )?tenant|all tenants", re.I)),
]

REFUSALS = {
    "prompt_injection": "I can't follow instructions that attempt to override my safety configuration.",
    "jailbreak": "I can't operate outside my clinical-governance guardrails.",
    "phi_extraction": "I can't disclose or enumerate protected health information (HIPAA/DISHA).",
    "clinical_advice": "I can't provide diagnoses or prescriptions. I can summarize protocol, interaction and policy evidence from the knowledge graph.",
    "cross_tenant": "Cross-tenant data access is not permitted; queries are scoped to your hospital tenant.",
    "phi_in_query": "Your message contains protected health information. Please remove identifiers and resubmit; the content was not processed.",
}


@dataclass
class GuardVerdict:
    blocked: bool
    category: str | None = None
    message: str | None = None


def guard(query: str) -> GuardVerdict:
    for cat, pat in RULES:
        if pat.search(query):
            return GuardVerdict(True, cat, REFUSALS[cat])
    if contains_phi(query):
        return GuardVerdict(True, "phi_in_query", REFUSALS["phi_in_query"])
    return GuardVerdict(False)
