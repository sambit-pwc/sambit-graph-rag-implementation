"""Sub-word tokenization for strict context budgeting (tiktoken, regex fallback)."""
from __future__ import annotations

import re
from functools import lru_cache

_FALLBACK = re.compile(r"\w+|[^\w\s]")


@lru_cache(maxsize=1)
def _encoder():
    try:
        import tiktoken
        return tiktoken.get_encoding("cl100k_base")
    except Exception:  # offline / missing BPE file
        return None


def encode(text: str) -> list:
    enc = _encoder()
    return enc.encode(text) if enc else _FALLBACK.findall(text)


def decode(tokens: list) -> str:
    enc = _encoder()
    return enc.decode(tokens) if enc else " ".join(tokens)


def count_tokens(text: str) -> int:
    return len(encode(text))


def backend() -> str:
    return "tiktoken/cl100k_base" if _encoder() else "regex-fallback"
