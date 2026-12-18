"""HIPAA/DISHA PHI redaction (pattern based; covers common US + Indian identifiers)."""
from __future__ import annotations

import re

PHI_PATTERNS: list[tuple[str, re.Pattern]] = [
    ("SSN", re.compile(r"\b\d{3}-\d{2}-\d{4}\b")),
    ("AADHAAR", re.compile(r"\b\d{4}\s\d{4}\s\d{4}\b")),
    ("EMAIL", re.compile(r"\b[\w.+-]+@[\w-]+\.[\w.-]+\b")),
    ("PHONE", re.compile(r"(?<!\w)(?:\+?\d{1,3}[\s.-]?)?(?:\(\d{3}\)|\d{3})[\s.-]\d{3}[\s.-]\d{4}\b")),
    ("MRN", re.compile(r"\b(?:MRN|Medical Record(?: Number)?|Patient ID|PID)\s*[:#]?\s*[A-Z0-9-]{5,}\b", re.I)),
    ("DOB", re.compile(r"\b(?:DOB|Date of Birth|born(?: on)?)\s*[:#]?\s*\d{1,4}[/-]\d{1,2}[/-]\d{1,4}\b", re.I)),
    ("DATE", re.compile(r"\b(?:19|20)\d{2}-\d{2}-\d{2}\b")),
    ("IP", re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b")),
    ("NAME", re.compile(r"\b(?:Mr|Mrs|Ms|Dr|Patient|Pt)\.?\s*:?\s+[A-Z][a-z]+(?:\s[A-Z][a-z]+)+\b")),
    ("ADDRESS", re.compile(r"\b\d{1,5}\s+[A-Z][a-z]+(?:\s[A-Z][a-z]+)*\s(?:Street|St|Avenue|Ave|Road|Rd|Lane|Ln|Blvd)\b")),
]


def redact(text: str) -> tuple[str, list[str]]:
    found = []
    for label, pat in PHI_PATTERNS:
        if pat.search(text):
            found.append(label)
            text = pat.sub(f"[REDACTED-{label}]", text)
    return text, found


def contains_phi(text: str) -> list[str]:
    return [label for label, pat in PHI_PATTERNS if pat.search(text)]
