"""Section-aware chunking: about 800 characters per chunk, 100 characters of overlap inside a long section."""
from __future__ import annotations

import re

MAX_CHARS = 800
OVERLAP = 100


def split_sections(md: str) -> list[tuple[str, str]]:
    """[(heading, body)] split at headings. Text before the first heading gets an empty heading."""
    sections: list[tuple[str, str]] = []
    heading, buf = "", []
    for line in md.splitlines():
        m = re.match(r"^#{1,4}\s+(.*)$", line)
        if m:
            if "".join(buf).strip():
                sections.append((heading, "\n".join(buf).strip()))
            heading, buf = m.group(1).strip(), []
        else:
            buf.append(line)
    if "".join(buf).strip():
        sections.append((heading, "\n".join(buf).strip()))
    return sections


def split_text(text: str, max_chars: int = MAX_CHARS, overlap: int = OVERLAP) -> list[str]:
    if len(text) <= max_chars:
        return [text]
    out, start = [], 0
    while start < len(text):
        end = min(start + max_chars, len(text))
        if end < len(text):
            # prefer a sentence or space boundary near the end of the window
            cut = max(text.rfind(". ", start, end), text.rfind("다. ", start, end), text.rfind(" ", start + max_chars - 150, end))
            if cut > start + max_chars // 2:
                end = cut + 1
        out.append(text[start:end].strip())
        if end >= len(text):
            break
        start = max(end - overlap, start + 1)
    return [c for c in out if c]


def chunk_markdown(md: str, prefix: str = "", one_per_section: bool = False) -> list[str]:
    """Chunks of 'heading\\nbody'. prefix is added to every chunk.
    one_per_section=True keeps every section as one chunk (used for the Level 1 field groups)."""
    chunks: list[str] = []
    for heading, body in split_sections(md):
        pieces = [body] if one_per_section else split_text(body)
        for piece in pieces:
            head = f"{heading}\n" if heading else ""
            chunks.append(f"{prefix}{head}{piece}".strip())
    return chunks
