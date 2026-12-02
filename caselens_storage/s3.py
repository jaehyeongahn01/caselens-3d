"""S3Storage: reads one fixed prefix of a shared bucket and mirrors it into the local cache.

The app reads only local files (the cache has the same layout as the repo). S3 is touched by sync and by
open_local() when a file is missing. Every key is validated and prefixed with CASELENS_S3_PREFIX; nothing outside
that prefix can be reached.
"""
import json
import os
import tempfile
from pathlib import Path
from typing import List, Optional

from .base import StorageError, SyncResult
from .layout import local_path, validate_key

CHUNK = 1024 * 1024


def _is_missing(err) -> bool:
    code = str(err.response.get("Error", {}).get("Code", ""))
    return code in ("404", "NoSuchKey", "NotFound")


class S3Storage:
    def __init__(self, settings, client=None):
        if not settings.s3_bucket or not settings.s3_prefix:
            raise StorageError("S3 bucket and prefix are required")
        self.settings = settings
        self.bucket, self.prefix = settings.s3_bucket, settings.s3_prefix
        if client is None:
            import boto3
            client = boto3.client("s3", region_name=settings.s3_region)  # default credential chain (EC2 role)
        self.client = client
        self.meta_dir = Path(settings.cache_dir) / ".s3meta"

    def _full(self, key: str) -> str:
        return self.prefix + validate_key(key)

    def _meta_path(self, key: str) -> Path:
        return self.meta_dir / (key + ".json")

    def _read_meta(self, key: str) -> Optional[dict]:
        try:
            return json.loads(self._meta_path(key).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None

    def exists(self, key: str) -> bool:
        from botocore.exceptions import ClientError
        try:
            self.client.head_object(Bucket=self.bucket, Key=self._full(key))
            return True
        except ClientError as e:
            if _is_missing(e):
                return False
            raise

    def read_bytes(self, key: str) -> bytes:
        from botocore.exceptions import ClientError
        try:
            return self.client.get_object(Bucket=self.bucket, Key=self._full(key))["Body"].read()
        except ClientError as e:
            if _is_missing(e):
                raise StorageError(f"not found: {key}") from e
            raise

    def list(self, prefix: str = "") -> List[str]:
        return [k for k, _ in self._list_objects(prefix)]

    def _list_objects(self, prefix: str = ""):
        if prefix:
            validate_key(prefix)
        out = []
        pages = self.client.get_paginator("list_objects_v2").paginate(Bucket=self.bucket, Prefix=self.prefix + prefix)
        for page in pages:
            for obj in page.get("Contents", []):
                k = obj["Key"]
                if k.startswith(self.prefix) and not k.endswith("/"):
                    out.append((k[len(self.prefix):], obj))
        return out

    def _download(self, key: str, dest: Path, etag: Optional[str], size: Optional[int]) -> int:
        """Stream to a temp file in the target directory, then os.replace. Returns bytes written."""
        resp = self.client.get_object(Bucket=self.bucket, Key=self._full(key))
        dest.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=str(dest.parent), prefix=".dl-")
        n = 0
        try:
            with os.fdopen(fd, "wb") as fh:
                body = resp["Body"]
                for chunk in iter(lambda: body.read(CHUNK), b""):
                    fh.write(chunk)
                    n += len(chunk)
            os.replace(tmp, dest)
        except BaseException:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise
        mp = self._meta_path(key)
        mp.parent.mkdir(parents=True, exist_ok=True)
        mp.write_text(json.dumps({"etag": etag or resp.get("ETag"), "size": size if size is not None else n}), encoding="utf-8")
        return n

    def open_local(self, key: str) -> Path:
        dest = local_path(self.settings, key)
        if dest is None:
            raise StorageError(f"key has no local location: {key!r}")
        if dest.is_file() and self._read_meta(key) is not None:
            return dest  # cached; no S3 call on the request path
        from botocore.exceptions import ClientError
        try:
            head = self.client.head_object(Bucket=self.bucket, Key=self._full(key))
        except ClientError as e:
            if _is_missing(e):
                raise StorageError(f"not found: {key}") from e
            raise
        self._download(key, dest, head.get("ETag"), head.get("ContentLength"))
        return dest

    def sync(self, prefix: str = "") -> SyncResult:
        """Download keys under prefix that have a local location and whose ETag/size differ from the cached copy."""
        res = SyncResult()
        for key, obj in self._list_objects(prefix):
            dest = local_path(self.settings, key)
            if dest is None:
                res.unmapped.append(key)
                continue
            meta = self._read_meta(key)
            if dest.is_file() and meta and meta.get("etag") == obj.get("ETag") and meta.get("size") == obj.get("Size"):
                res.skipped.append(key)
                continue
            res.bytes += self._download(key, dest, obj.get("ETag"), obj.get("Size"))
            res.downloaded.append(key)
        return res

    def latest_rag_version(self) -> str:
        version = self.read_bytes("rag-index/LATEST").decode("utf-8").strip()
        validate_key("rag-index/" + version)
        if "/" in version:
            raise StorageError(f"invalid rag-index version: {version!r}")
        return version
