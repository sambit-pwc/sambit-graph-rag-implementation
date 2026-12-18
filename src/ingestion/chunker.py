"""Step 2: entity-aware semantic chunking (500 tokens / 50 overlap by default).

* Splits on markdown section headers; each chunk is prefixed with its header path.
* Markdown tables are atomic (never split across chunks, so dosage tables stay
  attached to their contraindication text where they fit).
* Sentences are packed up to chunk_size; the last ~overlap tokens carry over.
* Each chunk keeps pointers to the entity ids it mentions (chunk -> entities);
  the reverse (entity -> chunks) is built at index time.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from src.config import HP
from src.ingestion.loaders import Document
from src.ingestion.normalizer import EntityNormalizer
from src.ingestion.tokenizer import count_tokens

_HEADER = re.compile(r"^(#{1,6})\s+(.*)$")
_SENT = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9])")


@dataclass
class Chunk:
    chunk_id: str
    doc_id: str
    tenant_id: str
    section: str
    text: str
    n_tokens: int
    entity_ids: list[str] = field(default_factory=list)


def _blocks(section_lines: list[str]) -> list[str]:
    """Group a section into atomic blocks: tables stay whole, prose becomes sentences."""
    blocks, table, prose = [], [], []
    def flush_prose():
        if prose:
            text = " ".join(prose)
            blocks.extend(s for s in _SENT.split(text) if s.strip())
            prose.clear()
    for ln in section_lines:
        if ln.strip().startswith("|"):
            flush_prose()
            table.append(ln)
        else:
            if table:
                blocks.append("\n".join(table)); table.clear()
            if ln.strip():
                prose.append(ln.strip())
            else:
                flush_prose()
    flush_prose()
    if table:
        blocks.append("\n".join(table))
    return blocks


def chunk_document(doc: Document, normalizer: EntityNormalizer,
                   chunk_size: int | None = None, overlap: int | None = None) -> list[Chunk]:
    size = chunk_size or HP.chunk_size
    overlap = HP.chunk_overlap if overlap is None else overlap
    sections, path, cur = [], [], []
    def close():
        if cur:
            sections.append((" > ".join(path), list(cur)))
            cur.clear()
    for line in doc.text.splitlines():
        m = _HEADER.match(line)
        if m:
            close()
            level = len(m.group(1))
            path[:] = path[: level - 1] + [m.group(2).strip()]
        else:
            cur.append(line)
    close()

    chunks: list[Chunk] = []
    for section, lines in sections:
        header = f"[{section}]\n" if section else ""
        hdr_tokens = count_tokens(header)
        budget = max(size - hdr_tokens, 32)
        buf: list[tuple[str, int]] = []
        def emit():
            if not buf:
                return
            body = "\n".join(b for b, _ in buf)
            text = header + body
            cid = f"{doc.doc_id}#c{len(chunks):03d}"
            chunks.append(Chunk(cid, doc.doc_id, doc.tenant_id, section, text, count_tokens(text),
                                normalizer.entity_ids(text)))
        for block in _blocks(lines):
            n = count_tokens(block)
            if buf and sum(t for _, t in buf) + n > budget:
                emit()
                # overlap: carry trailing blocks totalling <= overlap tokens
                carry, tot = [], 0
                for b, t in reversed(buf):
                    if tot + t > overlap:
                        break
                    carry.insert(0, (b, t)); tot += t
                buf = carry
            buf.append((block, n))
        emit()
    return chunks
