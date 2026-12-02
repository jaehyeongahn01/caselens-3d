"""Download open-access full texts from Europe PMC and store them as Markdown.

Reads data/documents/documents_manifest.json. Only documents with policy
"full_text" are stored. Before storing, the licence is re-checked against the
Europe PMC record (isOpenAccess and licence). A mismatch or a non-open licence
skips the document. quote_only and exclude documents are never downloaded.

Usage: .venv/bin/python scripts/collect_docs.py
"""
from __future__ import annotations

import datetime
import json
import re
import sys
import time
import xml.etree.ElementTree as ET
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
SOURCES = ROOT / "data" / "documents" / "documents_manifest.json"
DOCS = ROOT / "caselens_docs"
EPMC = "https://www.ebi.ac.uk/europepmc/webservices/rest"
OPEN_LICENCES = {"cc by", "cc0"}


def inner_text(el: ET.Element) -> str:
    """Text of an element; xref (citation markers) and tables are dropped."""
    parts: list[str] = []

    def walk(e: ET.Element) -> None:
        if e.tag in ("xref", "table-wrap", "fig", "supplementary-material"):
            if e.tail:
                parts.append(e.tail)
            return
        if e.text:
            parts.append(e.text)
        for c in e:
            walk(c)
            # tail of c is appended by walk(c) for skipped tags only; handle here for others
            if c.tag not in ("xref", "table-wrap", "fig", "supplementary-material") and c.tail:
                parts.append(c.tail)

    walk(el)
    return re.sub(r"\s+", " ", "".join(parts)).strip()


def render_sec(sec: ET.Element, depth: int, out: list[str]) -> None:
    title = sec.find("title")
    if title is not None:
        out.append("#" * min(depth, 4) + " " + inner_text(title))
    for child in sec:
        if child.tag == "p":
            t = inner_text(child)
            if t:
                out.append(t)
        elif child.tag == "list":
            for li in child.iter("list-item"):
                t = inner_text(li)
                if t:
                    out.append("- " + t)
        elif child.tag == "sec":
            render_sec(child, depth + 1, out)


def jats_to_markdown(xml_bytes: bytes, title: str) -> str:
    root = ET.fromstring(xml_bytes)
    out = [f"# {title}"]
    abstract = root.find(".//front/article-meta/abstract")
    if abstract is not None:
        out.append("## Abstract")
        for p in abstract.iter("p"):
            t = inner_text(p)
            if t:
                out.append(t)
    body = root.find("body")
    if body is not None:
        for child in body:
            if child.tag == "sec":
                render_sec(child, 2, out)
            elif child.tag == "p":
                t = inner_text(child)
                if t:
                    out.append(t)
    return "\n\n".join(out) + "\n"


def get(client: httpx.Client, url: str, **kw) -> httpx.Response:
    """GET with a few retries (Europe PMC answers 503 now and then)."""
    r = None
    for attempt in range(5):
        try:
            r = client.get(url, **kw)
        except httpx.TimeoutException:
            time.sleep(2 * (attempt + 1))
            continue
        if r.status_code < 500:
            r.raise_for_status()
            return r
        time.sleep(2 * (attempt + 1))
    r.raise_for_status()
    return r


def licence_of(client: httpx.Client, pmcid: str) -> tuple[str, bool]:
    r = get(
        client,
        f"{EPMC}/search",
        params={"query": f"PMCID:{pmcid}", "resultType": "core", "format": "json"},
    )
    rec = r.json()["resultList"]["result"][0]
    return (rec.get("license") or "").lower(), rec.get("isOpenAccess") == "Y"


def main() -> int:
    sources = json.loads(SOURCES.read_text(encoding="utf-8"))["documents"]
    stored = []
    today = datetime.date.today().isoformat()
    with httpx.Client(timeout=120, follow_redirects=True) as client:
        for d in sources:
            if d["policy"] != "full_text":
                print(f"skip {d['id']}: policy={d['policy']}")
                continue
            lic, is_oa = licence_of(client, d["pmcid"])
            if not is_oa or lic not in OPEN_LICENCES:
                print(f"skip {d['id']}: Europe PMC licence={lic!r} open={is_oa}")
                continue
            r = get(client, f"{EPMC}/{d['pmcid']}/fullTextXML")
            md = jats_to_markdown(r.content, d["title"])
            level_dir = DOCS / f"level{d['level']}"
            level_dir.mkdir(parents=True, exist_ok=True)
            path = level_dir / f"{d['id']}.md"
            path.write_text(md, encoding="utf-8")
            meta = {
                "doc_id": d["id"],
                "level": d["level"],
                "doc_type": "dataset_paper" if d["level"] == 2 else "guideline_or_review",
                "title": d["title"],
                "source_url": d["source_url"],
                "doi": d["doi"],
                "licence": d["licence"],
                "licence_europepmc": lic,
                "licence_verified": d["licence_verified"],
                "quote_only": False,
                "case_ids": [],
                "language": "en",
                "retrieved_at": today,
                "file": path.name,
            }
            path.with_suffix(".meta.json").write_text(
                json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8"
            )
            stored.append(d["id"])
            print(f"stored {d['id']}: {len(md)} chars, licence {lic}")
    print("stored:", stored)
    return 0


if __name__ == "__main__":
    sys.exit(main())
