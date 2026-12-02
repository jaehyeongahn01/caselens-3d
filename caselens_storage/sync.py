"""python -m caselens_storage.sync [--only viewer-assets,rag-index,...] [--dry-run]

Mirrors the needed S3 subsets into the local cache. Run it at deploy time and before the service starts.
Original DICOM/NIfTI/masks are not in the default set (the app does not read them at request time).
"""
import argparse
import sys

from caselens_config import SettingsError, get_settings

from .s3 import S3Storage

# everything the server reads at request time: viewer assets, case metadata, documents, RAG index, embedding model, label tables
DEFAULT_SUBSETS = ("viewer-assets", "case-metadata", "rag-documents", "rag-index", "models", "segmentation-masks")
ALL_SUBSETS = DEFAULT_SUBSETS + ("converted-mri", "original-mri")


def run(storage: S3Storage, subsets, dry_run=False, out=print) -> int:
    total = 0
    for name in subsets:
        prefix = name + "/"
        if name == "rag-index":
            prefix = f"rag-index/{storage.latest_rag_version()}/"
        if dry_run:
            keys = [k for k in storage.list(prefix)]
            out(f"{name}: {len(keys)} object(s) under {prefix}")
            total += len(keys)
            continue
        r = storage.sync(prefix)
        out(f"{name}: downloaded={len(r.downloaded)} skipped={len(r.skipped)} unmapped={len(r.unmapped)} bytes={r.bytes}")
        total += len(r.downloaded) + len(r.skipped)
    return total


def main(argv=None, storage=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m caselens_storage.sync")
    ap.add_argument("--only", help=f"comma-separated subsets. Default: {','.join(DEFAULT_SUBSETS)}. Available: {','.join(ALL_SUBSETS)}")
    ap.add_argument("--dry-run", action="store_true", help="list what exists under each subset; download nothing")
    a = ap.parse_args(argv)
    subsets = tuple(s.strip() for s in a.only.split(",") if s.strip()) if a.only else DEFAULT_SUBSETS
    bad = [s for s in subsets if s not in ALL_SUBSETS]
    if bad:
        print(f"unknown subset(s): {', '.join(bad)}", file=sys.stderr)
        return 2
    if storage is None:
        try:
            settings = get_settings()
        except SettingsError as e:
            print(f"settings error: {e}", file=sys.stderr)
            return 2
        if settings.storage_backend != "s3":
            print("CASELENS_STORAGE_BACKEND is not s3; nothing to sync", file=sys.stderr)
            return 2
        storage = S3Storage(settings)
    run(storage, subsets, a.dry_run)
    return 0


if __name__ == "__main__":
    sys.exit(main())
