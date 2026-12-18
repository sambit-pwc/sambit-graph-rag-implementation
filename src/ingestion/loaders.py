"""Step 1: ingest clinical PDFs, DOCX SOPs, markdown/text and FHIR JSON."""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path


@dataclass
class Document:
    doc_id: str
    tenant_id: str
    text: str
    source_path: str


def _pdf(path: Path) -> str:
    from pypdf import PdfReader
    return "\n".join((p.extract_text() or "") for p in PdfReader(str(path)).pages)


def _docx(path: Path) -> str:
    import docx
    lines = []
    for p in docx.Document(str(path)).paragraphs:
        style = (p.style.name or "").lower()
        if style.startswith("heading") and p.text.strip():
            level = int("".join(c for c in style if c.isdigit()) or 1)
            lines.append("#" * (level + 1 if level == 1 else level) + " " + p.text)
        else:
            lines.append(p.text)
    return "\n".join(lines)


def _fhir(path: Path) -> str:
    """Flatten a FHIR resource into header + sentences so facts stay together."""
    res = json.loads(path.read_text(encoding="utf-8"))
    title = res.get("code", {}).get("coding", [{}])[0].get("display", res.get("id", "resource"))
    lines = [f"# FHIR {res.get('resourceType', 'Resource')}: {title}", "## Statements"]
    coding = res.get("code", {}).get("coding", [])
    for c in coding:
        lines.append(f"Code {c.get('code')} display {c.get('display')}.")
    if res.get("synonym"):
        lines.append("Synonyms: " + ", ".join(res["synonym"]) + ".")
    lines.extend(res.get("x-statements", []))
    return "\n".join(lines)


def load_file(path: Path, tenant_id: str) -> Document | None:
    ext = path.suffix.lower()
    if ext in (".md", ".txt"):
        text = path.read_text(encoding="utf-8")
    elif ext == ".json":
        text = _fhir(path)
    elif ext == ".docx":
        text = _docx(path)
    elif ext == ".pdf":
        text = _pdf(path)
    else:
        return None
    return Document(doc_id=path.stem, tenant_id=tenant_id, text=text, source_path=str(path))


def load_corpus(corpus_dir: Path, tenant_id: str) -> list[Document]:
    root = Path(corpus_dir) / tenant_id
    docs = []
    for p in sorted(root.glob("*")):
        d = load_file(p, tenant_id)
        if d and d.text.strip():
            docs.append(d)
    return docs
