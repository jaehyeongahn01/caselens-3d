"""Build the local index: python -m caselens_rag.build

Reads caselens_docs/level{1,2,3}/*.md with their .meta.json sidecars, chunks them, embeds them with the local
multilingual model and writes caselens_docs/index/{index.faiss,chunks.jsonl,index_info.json}.
quote_only documents (data/documents/documents_manifest.json) are never read as full text; only their
quote_snippets (short excerpts with a citation) are indexed.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

from . import DOCS_DIR, SOURCES_MANIFEST
from .chunker import chunk_markdown
from .facts import LABEL
from .store import VectorStore

SNIPPET_MAX_CHARS = 300
RECORD_KEYS = ("doc_id", "level", "doc_type", "title", "source_url", "doi", "licence", "licence_verified",
               "quote_only", "case_ids", "language", "retrieved_at")
PATIENT_RE = re.compile(r"^ReMIND-\d{3}$")


def _check_meta(meta: dict, level: int) -> None:
    missing = [k for k in RECORD_KEYS if k not in meta]
    if missing:
        raise ValueError(f"{meta.get('doc_id')}: meta is missing {missing}")
    if meta["level"] != level:
        raise ValueError(f"{meta['doc_id']}: level {meta['level']} stored under level{level}")
    if level == 1:
        ids = meta["case_ids"]
        if len(ids) != 1 or not PATIENT_RE.match(ids[0]):
            raise ValueError(f"{meta['doc_id']}: a level 1 document needs exactly one patient id in case_ids")
    elif meta["case_ids"]:
        raise ValueError(f"{meta['doc_id']}: level {level} documents apply to all cases, case_ids must be empty")
    if not meta["source_url"] or not meta["licence"]:
        raise ValueError(f"{meta['doc_id']}: source_url and licence are required")


def load_sources(manifest_path: Path = SOURCES_MANIFEST) -> list[dict]:
    return json.loads(manifest_path.read_text(encoding="utf-8"))["documents"]


def collect_chunks(docs_dir: Path = DOCS_DIR, sources: list[dict] | None = None) -> list[dict]:
    sources = load_sources() if sources is None else sources
    policy = {s["id"]: s["policy"] for s in sources}
    chunks: list[dict] = []
    for level in (1, 2, 3):
        for meta_path in sorted((docs_dir / f"level{level}").glob("*.meta.json")):
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            _check_meta(meta, level)
            if policy.get(meta["doc_id"], "full_text") != "full_text":
                raise ValueError(f"{meta['doc_id']}: manifest policy is {policy[meta['doc_id']]}, full text must not be stored")
            md = (meta_path.parent / meta["file"]).read_text(encoding="utf-8")
            if level == 1:
                pieces = chunk_markdown(md, prefix=f"[{LABEL} | {meta['case_ids'][0]}]\n", one_per_section=True)
            else:
                pieces = chunk_markdown(md)
            for i, text in enumerate(pieces):
                rec = {k: meta[k] for k in RECORD_KEYS}
                rec.update(chunk_id=f"{meta['doc_id']}#{i:02d}", text=text)
                chunks.append(rec)
    # short quotes of quote_only documents
    for s in sources:
        if s["policy"] != "quote_only":
            continue
        for j, q in enumerate(s.get("quote_snippets", [])):
            if not q.get("citation") or not q.get("text"):
                raise ValueError(f"{s['id']}: quote snippet {j} needs text and citation")
            if len(q["text"]) > SNIPPET_MAX_CHARS:
                raise ValueError(f"{s['id']}: quote snippet {j} is longer than {SNIPPET_MAX_CHARS} characters")
            chunks.append({
                "doc_id": s["id"], "chunk_id": f"{s['id']}#q{j:02d}", "level": s["level"], "doc_type": "quote",
                "title": s["title"], "source_url": s["source_url"], "doi": s["doi"], "licence": s["licence"],
                "licence_verified": s["licence_verified"], "quote_only": True, "case_ids": [],
                "language": "en", "retrieved_at": "", "text": f"{q['text']} (출처: {q['citation']}, {q.get('locator', '')})",
            })
    return chunks


def build_index(embedder, docs_dir: Path = DOCS_DIR, out_dir: Path | None = None, sources: list[dict] | None = None) -> VectorStore:
    chunks = collect_chunks(docs_dir, sources)
    if not chunks:
        raise ValueError("no chunks to index")
    vectors = embedder.embed_passages([c["text"] for c in chunks])
    store = VectorStore(vectors.shape[1])
    store.add(vectors, chunks)
    store.save(out_dir or docs_dir / "index", getattr(embedder, "model_name", "unknown"))
    return store


def main() -> int:
    from .embed import E5Embedder

    store = build_index(E5Embedder())
    by_level = {lv: sum(1 for c in store.chunks if c["level"] == lv) for lv in (1, 2, 3)}
    print(f"indexed {len(store)} chunks, by level: {by_level}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
