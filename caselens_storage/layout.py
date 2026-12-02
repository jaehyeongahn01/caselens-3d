"""Logical key (S3 layout) <-> local path. Both backends use the same table, so the S3 cache mirrors the repo layout.

Areas are resolved through Settings: data (data/), viewer (neuropath_web/data), docs (caselens_docs),
rag_index (caselens_docs/index), models.
"""
import re
from pathlib import Path
from typing import Optional, Tuple

from .base import StorageKeyError

PID = r"(ReMIND-\d{3})"
_RULES = [
    (re.compile(rf"original-mri/remind/{PID}/dicom/(.+)"), "data", r"ReMIND/dicom/\1/\2"),
    (re.compile(rf"converted-mri/remind/{PID}/([^/]+)"), "data", r"ReMIND/nifti/\1/\2"),
    (re.compile(rf"segmentation-masks/remind/{PID}/([^/]+)"), "data", r"ReMIND/nifti/\1/\2"),
    (re.compile(r"viewer-assets/(?:cases|shared|brats-regression)/([^/]+)"), "viewer", r"\1"),
    (re.compile(rf"case-metadata/remind/{PID}/imaging-stats_(pre|intra)\.json"), "data", r"caselens/imaging/\1_\2.json"),
    (re.compile(rf"case-metadata/remind/{PID}/case-record\.json"), "docs", r"cases/\1.json"),
    (re.compile(r"case-metadata/source-tables/([^/]+)"), "data", r"ReMIND/\1"),
    (re.compile(r"rag-documents/documents_manifest\.json"), "data", "documents/documents_manifest.json"),
    (re.compile(r"rag-documents/level1-case-fact-sheets/([^/]+)"), "docs", r"level1/\1"),
    (re.compile(r"rag-documents/level2-paper-summaries/([^/]+)"), "docs", r"level2/\1"),
    (re.compile(r"rag-documents/level3-public-literature/([^/]+)"), "docs", r"level3/\1"),
    (re.compile(r"rag-index/([^/]+)/([^/]+)"), "rag_index", r"\2"),
    (re.compile(r"models/(.+)"), "models", r"\1"),
]
# Local directories walked by LocalStorage.list, as (area, relative dir).
SCAN_DIRS = [
    ("data", "ReMIND/dicom"), ("data", "ReMIND/nifti"), ("data", "caselens/imaging"), ("data", "documents"),
    ("viewer", ""), ("docs", "cases"), ("docs", "level1"), ("docs", "level2"), ("docs", "level3"),
    ("rag_index", ""), ("models", ""),
]
LOCAL_RAG_VERSION = "local"


def validate_key(key: str) -> str:
    if not isinstance(key, str) or not key or key.startswith("/") or "\\" in key or "\x00" in key:
        raise StorageKeyError(f"invalid key: {key!r}")
    if any(part in ("", ".", "..") for part in key.rstrip("/").split("/")):
        raise StorageKeyError(f"invalid key: {key!r}")
    return key


def map_key(key: str) -> Optional[Tuple[str, str]]:
    """(area, relative path) for a key, or None when the key has no local location (README, manifests, LATEST...)."""
    validate_key(key)
    for rx, area, tmpl in _RULES:
        m = rx.fullmatch(key)
        if m:
            return area, m.expand(tmpl)
    return None


def reverse_key(area: str, rel: str) -> Optional[str]:
    """Logical key for a local file, or None when the file is not part of the layout."""
    rel = rel.replace("\\", "/")
    patterns = {
        "data": [
            (rf"ReMIND/dicom/{PID}/(.+)", r"original-mri/remind/\1/dicom/\2"),
            (rf"ReMIND/nifti/{PID}/((?:.*_seg_.*|seg_labels\.json))", r"segmentation-masks/remind/\1/\2"),
            (rf"ReMIND/nifti/{PID}/([^/]+)", r"converted-mri/remind/\1/\2"),
            (rf"caselens/imaging/{PID}_(pre|intra)\.json", r"case-metadata/remind/\1/imaging-stats_\2.json"),
            (r"documents/documents_manifest\.json", "rag-documents/documents_manifest.json"),
        ],
        "viewer": [
            (r"(ReMIND-\d{3}_(?:pre|intra)\.js)", r"viewer-assets/cases/\1"),
            (r"(BraTS-[^/]+\.js)", r"viewer-assets/brats-regression/\1"),
            (r"([^/]+\.js)", r"viewer-assets/shared/\1"),
        ],
        "docs": [
            (rf"cases/{PID}\.json", r"case-metadata/remind/\1/case-record.json"),
            (r"level1/([^/]+)", r"rag-documents/level1-case-fact-sheets/\1"),
            (r"level2/([^/]+)", r"rag-documents/level2-paper-summaries/\1"),
            (r"level3/([^/]+)", r"rag-documents/level3-public-literature/\1"),
        ],
        "rag_index": [(r"([^/]+)", rf"rag-index/{LOCAL_RAG_VERSION}/\1")],
        "models": [(r"(.+)", r"models/\1")],
    }
    for pat, tmpl in patterns.get(area, []):
        m = re.fullmatch(pat, rel)
        if m:
            return m.expand(tmpl)
    if area == "data" and rel.startswith("ReMIND/") and rel.count("/") == 1 and rel.endswith(".xlsx"):
        return "case-metadata/source-tables/" + rel.split("/", 1)[1]
    return None


def area_roots(settings) -> dict:
    return {
        "data": Path(settings.data_root), "viewer": Path(settings.viewer_asset_dir), "docs": Path(settings.docs_dir),
        "rag_index": Path(settings.rag_index_dir), "models": Path(settings.model_cache_dir),
    }


def local_path(settings, key: str) -> Optional[Path]:
    mapped = map_key(key)
    if mapped is None:
        return None
    area, rel = mapped
    root = area_roots(settings)[area]
    path = (root / rel).resolve()
    if root.resolve() not in path.parents:
        raise StorageKeyError(f"key escapes the storage root: {key!r}")
    return path
