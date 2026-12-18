"""Codebase graph index (AST map): module -> symbols and module -> module import edges.
Used during development to give an assistant the structure (docs/code_graph.json, ~2 KB per module)
instead of stuffing whole files into context. Regenerate: python scripts/code_graph.py"""
from __future__ import annotations

import ast
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def main():
    mods, edges = {}, set()
    for p in sorted((ROOT / "src").rglob("*.py")):
        if p.name == "__init__.py":
            continue
        name = ".".join(p.relative_to(ROOT).with_suffix("").parts)
        tree = ast.parse(p.read_text(encoding="utf-8"))
        syms = []
        for n in tree.body:
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
                syms.append({"kind": "def", "name": n.name, "line": n.lineno, "doc": (ast.get_docstring(n) or "").split("\n")[0][:100]})
            elif isinstance(n, ast.ClassDef):
                syms.append({"kind": "class", "name": n.name, "line": n.lineno, "doc": (ast.get_docstring(n) or "").split("\n")[0][:100],
                             "methods": [m.name for m in n.body if isinstance(m, ast.FunctionDef)]})
        for n in ast.walk(tree):
            if isinstance(n, ast.ImportFrom) and n.module and n.module.startswith("src"):
                edges.add((name, n.module))
            elif isinstance(n, ast.Import):
                edges.update((name, a.name) for a in n.names if a.name.startswith("src"))
        mods[name] = {"doc": (ast.get_docstring(tree) or "").split("\n")[0][:140], "lines": len(p.read_text().splitlines()), "symbols": syms}
    out = ROOT / "docs"
    out.mkdir(exist_ok=True)
    (out / "code_graph.json").write_text(json.dumps({"modules": mods, "imports": sorted(edges)}, indent=1))
    mm = ["graph LR"] + [f'  {a.replace(".", "_")}["{a}"] --> {b.replace(".", "_")}["{b}"]' for a, b in sorted(edges)]
    (out / "code_graph.mmd").write_text("\n".join(mm) + "\n")
    print(f"{len(mods)} modules, {len(edges)} import edges")


if __name__ == "__main__":
    main()
