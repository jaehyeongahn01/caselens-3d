"""Tiny .env parser: KEY=VALUE lines, '#' comments, optional single or double quotes. No variable expansion."""
from pathlib import Path


def parse_env_text(text: str) -> dict:
    out = {}
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        if line.startswith("export "):
            line = line[len("export "):].lstrip()
        key, _, value = line.partition("=")
        key, value = key.strip(), value.strip()
        if not key:
            continue
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        else:
            # An unquoted value ends at " #" (inline comment).
            idx = value.find(" #")
            if idx >= 0:
                value = value[:idx].rstrip()
        out[key] = value
    return out


def read_env_file(path) -> dict:
    p = Path(path)
    if not p.is_file():
        return {}
    return parse_env_text(p.read_text(encoding="utf-8"))
