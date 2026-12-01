"""Lexical retrieval (BM25) over schema cards and business-glossary docs.

BM25 is deliberately chosen over embeddings: it runs offline, needs no
vector store, and works well on schema text where exact names matter
("SalesOrderHeader", "ListPrice"). The interface is small, so an
embedding retriever can be dropped in later.
"""
from __future__ import annotations

import re
from pathlib import Path

from rank_bm25 import BM25Okapi

from .schema import Doc

_TOKEN = re.compile(r"[A-Za-z]+|\d+")


def tokenize(text: str) -> list[str]:
    """Lower-case word tokens, also splitting CamelCase (SalesOrderHeader -> sales order header)."""
    tokens: list[str] = []
    for word in _TOKEN.findall(text):
        parts = re.findall(r"[A-Z]+(?=[A-Z][a-z])|[A-Z]?[a-z]+|[A-Z]+|\d+", word) or [word]
        tokens.extend(p.lower() for p in parts)
        if len(parts) > 1:
            tokens.append(word.lower())
    return tokens


def load_glossary(docs_dir: Path) -> list[Doc]:
    """Each '## Heading' section in docs/*.md becomes one glossary doc."""
    docs: list[Doc] = []
    if not docs_dir.exists():
        return docs
    for path in sorted(docs_dir.glob("*.md")):
        sections = re.split(r"^## ", path.read_text(encoding="utf-8"), flags=re.MULTILINE)
        for sec in sections[1:]:
            title, _, body = sec.partition("\n")
            docs.append(Doc(id=f"glossary:{title.strip()}", title=title.strip(),
                            text=f"{title.strip()}\n{body.strip()}", kind="glossary"))
    return docs


class Retriever:
    def __init__(self, docs: list[Doc]):
        if not docs:
            raise ValueError("Retriever needs at least one document.")
        self.docs = docs
        self._bm25 = BM25Okapi([tokenize(d.text) for d in docs])

    def search(self, query: str, k: int = 4, min_tables: int = 1) -> list[Doc]:
        scores = self._bm25.get_scores(tokenize(query))
        ranked = sorted(zip(scores, self.docs), key=lambda x: x[0], reverse=True)
        top = [d for s, d in ranked[:k] if s > 0]
        # Always return at least `min_tables` table cards so the model has a schema to work with.
        if sum(d.kind == "table" for d in top) < min_tables:
            for _, d in ranked:
                if d.kind == "table" and d not in top:
                    top.append(d)
                    if sum(x.kind == "table" for x in top) >= min_tables:
                        break
        # Pull in tables referenced by a selected table's foreign keys, so joins are possible.
        return self._with_fk_neighbours(top)

    def _with_fk_neighbours(self, docs: list[Doc]) -> list[Doc]:
        by_title = {d.title: d for d in self.docs if d.kind == "table"}
        out = list(docs)
        for d in docs:
            if d.kind != "table":
                continue
            for ref in re.findall(r"-> ([\w.]+)\(", d.text):
                n = by_title.get(ref)
                if n and n not in out:
                    out.append(n)
        return out
