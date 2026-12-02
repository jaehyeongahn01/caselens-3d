"""LocalStorage: logical keys resolved to local files (repo layout or hospital-managed storage)."""
from pathlib import Path
from typing import List

from .base import StorageError, StorageKeyError, SyncResult
from .layout import SCAN_DIRS, area_roots, local_path, reverse_key, validate_key


class LocalStorage:
    def __init__(self, settings):
        self.settings = settings

    def _path(self, key: str) -> Path:
        p = local_path(self.settings, key)
        if p is None:
            raise StorageKeyError(f"key has no local location: {key!r}")
        return p

    def exists(self, key: str) -> bool:
        p = local_path(self.settings, key)
        return p is not None and p.is_file()

    def read_bytes(self, key: str) -> bytes:
        p = self._path(key)
        if not p.is_file():
            raise StorageError(f"not found: {key}")
        return p.read_bytes()

    def open_local(self, key: str) -> Path:
        p = self._path(key)
        if not p.is_file():
            raise StorageError(f"not found: {key}")
        return p

    def list(self, prefix: str = "") -> List[str]:
        if prefix:
            validate_key(prefix)
        roots, keys = area_roots(self.settings), []
        for area, rel in SCAN_DIRS:
            base = roots[area] / rel if rel else roots[area]
            if not base.is_dir():
                continue
            for f in base.rglob("*"):
                if not f.is_file():
                    continue
                key = reverse_key(area, f.relative_to(roots[area]).as_posix())
                if key and key.startswith(prefix):
                    keys.append(key)
        return sorted(set(keys))

    def sync(self, prefix: str = "") -> SyncResult:
        """Nothing to mirror: the files are already local."""
        return SyncResult()
