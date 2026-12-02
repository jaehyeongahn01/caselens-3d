"""Storage interface. Keys are logical keys in the S3 layout, e.g. 'viewer-assets/cases/ReMIND-013_pre.js'.

Extension points (documented only, no code yet): an ImagingSource for PACS and a ClinicalSource for EMR would sit
next to Storage here, and a model-provider interface next to caselens_agent/config.py.
"""
from pathlib import Path
from typing import List, Protocol


class StorageError(Exception):
    pass


class StorageKeyError(StorageError):
    """Key is malformed, escapes the layout, or has no place in the local layout."""


class Storage(Protocol):
    def exists(self, key: str) -> bool: ...
    def read_bytes(self, key: str) -> bytes: ...
    def open_local(self, key: str) -> Path:
        """Local file path for the key (S3 backend: downloads into the cache first when missing or stale)."""
    def list(self, prefix: str = "") -> List[str]: ...
    def sync(self, prefix: str = "") -> "SyncResult": ...


class SyncResult:
    def __init__(self):
        self.downloaded: List[str] = []
        self.skipped: List[str] = []
        self.unmapped: List[str] = []
        self.bytes = 0

    def __repr__(self):
        return f"SyncResult(downloaded={len(self.downloaded)}, skipped={len(self.skipped)}, unmapped={len(self.unmapped)}, bytes={self.bytes})"
