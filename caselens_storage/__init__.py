"""Storage adapters (local, s3) behind one logical key layout."""
from .base import Storage, StorageError, StorageKeyError, SyncResult
from .local import LocalStorage
from .s3 import S3Storage


def make_storage(settings, client=None):
    return S3Storage(settings, client) if settings.storage_backend == "s3" else LocalStorage(settings)


__all__ = ["Storage", "StorageError", "StorageKeyError", "SyncResult", "LocalStorage", "S3Storage", "make_storage"]
