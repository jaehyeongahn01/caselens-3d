"""Filtered retrieval. The level and case-id rules are enforced here, in code, not in a prompt.

Rules:
- Level 1 (case fact sheet) chunks are returned only when the requested patient id is in the chunk's case_ids.
- search_medical_literature searches levels 2 and 3 only.
- search_case_documents searches level 1 of the given case plus level 2.
- quote_only chunks are cut to 300 characters. top_k is capped at 8.
"""
from __future__ import annotations

import copy
import re
from pathlib import Path

from caselens_config import get_settings
from . import DOCS_DIR
from .embed import E5Embedder
from .store import VectorStore

MAX_TOP_K = 8
QUOTE_MAX_CHARS = 300
LEXICAL_BOOST = 0.005
INDEX_DIR = get_settings().rag_index_dir
_CASE_RE = re.compile(r"^(ReMIND-\d{3})(?:_(?:pre|intra))?$")


def patient_id(case_id: str | None) -> str | None:
    """'ReMIND-013_pre' or 'ReMIND-013' -> 'ReMIND-013'. None stays None. Anything else is an error."""
    if case_id is None:
        return None
    m = _CASE_RE.match(case_id) if isinstance(case_id, str) else None
    if not m:
        raise ValueError(f"invalid case id {case_id!r}")
    return m.group(1)


def allowed(chunk: dict, levels: set[int], patient: str | None) -> bool:
    """The single filter rule."""
    lvl = chunk.get("level")
    if lvl not in levels:
        return False
    if lvl == 1:
        return patient is not None and patient in chunk.get("case_ids", [])
    return True


def citation_tag(chunk: dict) -> str:
    return f"[{chunk['chunk_id']} | L{chunk['level']}]"


class Retriever:
    def __init__(self, store: VectorStore, embedder):
        self.store = store
        self.embedder = embedder

    @classmethod
    def from_disk(cls, index_dir: Path = INDEX_DIR, embedder=None) -> "Retriever":
        return cls(VectorStore.load(index_dir), embedder or E5Embedder())

    def _search(self, query: str, levels: set[int], patient: str | None, top_k: int) -> list[dict]:
        if not isinstance(query, str) or not query.strip():
            raise ValueError("query must be a non-empty string")
        if isinstance(top_k, bool) or not isinstance(top_k, int) or top_k < 1:
            raise ValueError("top_k must be a positive integer")
        top_k = min(top_k, MAX_TOP_K)
        ranked = self.store.search_all(self.embedder.embed_query(query))
        terms = {t for t in re.findall(r"[a-z]{5,}", query.lower())}
        if terms:   # small lexical boost: a chunk that literally contains a distinctive English query word ranks a bit higher
            ranked = sorted(ranked, key=lambda sc: -(sc[0] + LEXICAL_BOOST * sum(t in sc[1]["text"].lower() for t in terms)))
        out = []
        for score, chunk in ranked:
            if not allowed(chunk, levels, patient):
                continue
            c = copy.deepcopy(chunk)
            if c.get("quote_only"):
                c["text"] = c["text"][:QUOTE_MAX_CHARS]
            c["score"] = round(score, 4)
            c["citation"] = citation_tag(c)
            out.append(c)
            if len(out) == top_k:
                break
        return out

    def search_case_documents(self, query: str, case_id: str | None, top_k: int = 5) -> list[dict]:
        """Level 1 of this case and level 2. Without a case id only level 2 is searched."""
        return self._search(query, {1, 2}, patient_id(case_id), top_k)

    def search_medical_literature(self, query: str, top_k: int = 5) -> list[dict]:
        """Levels 2 and 3 only. Never level 1."""
        return self._search(query, {2, 3}, None, top_k)
    def level1_chunks(self, case_id: str) -> list[dict]:
        """All Level 1 chunks of the case's patient (the case fact sheet). Same filter rule as search."""
        patient = patient_id(case_id)
        out = []
        for chunk in self.store.chunks:
            if allowed(chunk, {1}, patient):
                c = copy.deepcopy(chunk)
                c["citation"] = citation_tag(c)
                out.append(c)
        return out
