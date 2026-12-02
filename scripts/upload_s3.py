"""Allow-list upload of CaseLens P2 assets to S3 (one bucket, one prefix only).

    python -m scripts.upload_s3 --dry-run   # local only: write listing, no AWS call
    python -m scripts.upload_s3 --upload    # upload (skips keys already present with the same size and sha256)
    python -m scripts.upload_s3 --verify    # list prefix, compare keys/sizes/sha256 with the manifests

Only files named by the allow-list below are ever read. Nothing is deleted. Bucket settings are never touched.
"""
import argparse
import concurrent.futures as cf
import hashlib
import json
import re
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BUCKET = "your-bucket"
PREFIX = "your/prefix/"
REGION = "ap-northeast-2"
TASK_DIR = ROOT / ".agents" / "tasks" / "caselens-aws"
RAG_VERSION = "e5-small-v1-2026-12-01"
QUOTE_ONLY_IDS = ("who-cns5-summary", "cimpact-update12")  # also read from documents_manifest.json
BRATS_VIEWER = [f"BraTS-GLI-{n}-100.js" for n in ("02132", "02169", "02307", "02338", "02773")]
SHARED_JS = ["atlas.js", "vessel.js", "cases.js"]
PATIENTS = ["ReMIND-013", "ReMIND-066", "ReMIND-110"]
# Defence in depth: a local path or key matching any of these is refused even if the allow-list names it.
DENY = re.compile(r"(\.pem$|(^|/)\.env|\.ipynb$|\.pdf$|(^|/)\.aws(/|$)|(^|/)\.venv(/|$)|(^|/)\.backups(/|$)|"
                  r"(^|/)outputs(/|$)|(^|/)sartaj(/|$)|(^|/)brisc_review(/|$)|(^|/)BraTS2024(/|$)|사진|제출파일|"
                  r"__pycache__|\.DS_Store$|\.pytest_cache)")
ALLOWED_ROOTS = [ROOT / "data" / "ReMIND", ROOT / "data" / "atlas", ROOT / "data" / "caselens",
                 ROOT / "data" / "documents", ROOT / "neuropath_web" / "data", ROOT / "caselens_docs"]
HF_SNAPSHOT_GLOB = Path.home() / ".cache/huggingface/hub/models--intfloat--multilingual-e5-small/snapshots"

README_TXT = """CaseLens 3D (project P2) assets. Bucket your-bucket, prefix your/prefix/.
Folders: original-mri, converted-mri, segmentation-masks, original-atlas, viewer-assets, case-metadata,
rag-documents, rag-index (LATEST points to the current version folder), models, manifests.
Data: ReMIND (TCIA, CC BY 4.0, DOI 10.7937/3RAG-D070). See manifests/data-sources.md.
Not uploaded: raw BraTS 2024, other project data, outputs, keys, credentials, notebooks, PDFs, quote_only document text.
"""
DATA_SOURCES_MD = """# Data sources
- ReMIND: The Cancer Imaging Archive, https://www.cancerimagingarchive.net/collection/remind/ , DOI 10.7937/3RAG-D070, CC BY 4.0. Each DICOM series folder carries its own LICENSE file.
- ReMIND paper: DOI 10.1038/s41597-024-03295-z (CC BY 4.0).
- Atlases (original-atlas/): Harvard-Oxford (FSL, see original-atlas/SOURCE.txt for licence note), vessel probabilities Mouche & Forkert 2019.
- BraTS 2024: only 5 pre-computed viewer files under viewer-assets/brats-regression/ (regression tests). Raw BraTS is not stored.
- models/multilingual-e5-small: Hugging Face intfloat/multilingual-e5-small snapshot; licence MIT (stated in the model card README.md).
- RAG documents: only policy full_text documents. quote_only documents (who-cns5-summary, cimpact-update12) have no text here.
"""


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(8 * 1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def files_under(base: Path):
    for p in sorted(base.rglob("*")):
        if p.is_file() and not p.is_symlink() and p.name != ".DS_Store":
            yield p


class Item:
    def __init__(self, key, path=None, data=None, note=""):
        self.key, self.path, self.data, self.note = key, path, data, note
        self.size = len(data) if data is not None else path.stat().st_size
        self.sha256 = hashlib.sha256(data).hexdigest() if data is not None else None
        self.local = str(path.relative_to(ROOT)) if path is not None and ROOT in path.parents else (
            f"hf-snapshot:{path.name}" if path is not None else "generated")


def check_item(it: Item):
    if it.key.startswith("/") or ".." in it.key.split("/") or DENY.search(it.key):
        raise SystemExit(f"bad or denied key: {it.key}")
    if it.path is None:
        return
    if it.local.startswith("hf-snapshot/"):
        hub = HF_SNAPSHOT_GLOB.parent.parent
        if not (HF_SNAPSHOT_GLOB.parent in it.path.parents or hub / "blobs" in it.path.parents):  # blobs only
            raise SystemExit(f"snapshot file resolves outside the model cache: {it.path}")
        return
    rel = str(it.path.relative_to(ROOT)) if ROOT in it.path.parents else str(it.path)
    if DENY.search(rel) or not any(r in it.path.parents for r in ALLOWED_ROOTS):
        raise SystemExit(f"local path not allowed: {it.path}")


def inspect_quote_only():
    """Return (report lines, ok). Looks for quote_only chunks/files before anything is uploaded."""
    lines, ok = [], True
    manifest = json.loads((ROOT / "data/documents/documents_manifest.json").read_text(encoding="utf-8"))
    q_ids = {d["id"] for d in manifest["documents"] if d.get("policy") == "quote_only"} | set(QUOTE_ONLY_IDS)
    lines.append(f"quote_only ids (manifest policy): {sorted(q_ids)}")
    chunks = [json.loads(l) for l in open(ROOT / "caselens_docs/index/chunks.jsonl", encoding="utf-8")]
    by_doc = {}
    for c in chunks:
        by_doc.setdefault(c["doc_id"], []).append(c)
    lines.append(f"chunks.jsonl: {len(chunks)} chunks, doc_ids: " + ", ".join(f"{k}={len(v)}" for k, v in sorted(by_doc.items())))
    flagged = [c for c in chunks if c.get("quote_only") or c["doc_id"] in q_ids]
    lines.append(f"chunks with quote_only=true or doc_id in quote_only ids: {len(flagged)}")
    lines.append("distinct quote_only field values: " + str(sorted({str(c.get('quote_only')) for c in chunks})))
    hits = [c["chunk_id"] for c in chunks if any(q in json.dumps(c, ensure_ascii=False).lower()
                                                  for q in ("who-cns5-summary", "cimpact-update12", "pmc8328013", "pmc13391642",
                                                            "10.1093/neuonc/noab106", "10.1007/s00401-026-03058-7"))]
    lines.append(f"chunks mentioning those ids/PMCIDs/DOIs anywhere: {len(hits)}")
    docs_files = [p for p in (ROOT / "caselens_docs").rglob("*") if p.is_file()
                  and any(q in p.name for q in q_ids)]
    lines.append(f"files under caselens_docs named after quote_only ids: {len(docs_files)}")
    if flagged or hits or docs_files:
        ok = False
    return lines, ok


def build_items():
    items = []

    def add(key, path, note=""):
        items.append(Item(key, path=path, note=note))

    d = ROOT / "data"
    for pid in PATIENTS:
        for p in files_under(d / "ReMIND/dicom" / pid):
            add(f"original-mri/remind/{pid}/dicom/{p.relative_to(d / 'ReMIND/dicom' / pid).as_posix()}", p)
        for p in files_under(d / "ReMIND/nifti" / pid):
            n = p.name
            seg = "_seg_" in n or n == "seg_labels.json"
            add(f"{'segmentation-masks' if seg else 'converted-mri'}/remind/{pid}/{n}", p)
    for p in sorted((d / "ReMIND").glob("*.xlsx")):
        add(f"case-metadata/source-tables/{p.name}", p)
    for p in files_under(d / "atlas"):
        add(f"original-atlas/{p.relative_to(d / 'atlas').as_posix()}", p)
    for p in sorted((d / "caselens/imaging").glob("ReMIND-*_*.json")):
        m = re.fullmatch(r"(ReMIND-\d{3})_(pre|intra)\.json", p.name)
        add(f"case-metadata/remind/{m.group(1)}/imaging-stats_{m.group(2)}.json", p)
    for pid in PATIENTS:
        add(f"case-metadata/remind/{pid}/case-record.json", ROOT / f"caselens_docs/cases/{pid}.json")
    web = ROOT / "neuropath_web/data"
    for pid in PATIENTS:
        for ph in ("pre", "intra"):
            add(f"viewer-assets/cases/{pid}_{ph}.js", web / f"{pid}_{ph}.js")
    for n in SHARED_JS:
        add(f"viewer-assets/shared/{n}", web / n)
    for n in BRATS_VIEWER:
        add(f"viewer-assets/brats-regression/{n}", web / n)
    add("rag-documents/documents_manifest.json", d / "documents/documents_manifest.json")
    for lvl, sub in (("level1", "level1-case-fact-sheets"), ("level2", "level2-paper-summaries"),
                     ("level3", "level3-public-literature")):
        for p in files_under(ROOT / "caselens_docs" / lvl):
            add(f"rag-documents/{sub}/{p.name}", p)
    for n in ("index.faiss", "chunks.jsonl", "index_info.json"):
        add(f"rag-index/{RAG_VERSION}/{n}", ROOT / "caselens_docs/index" / n)
    snaps = sorted(p for p in HF_SNAPSHOT_GLOB.iterdir() if p.is_dir())
    if len(snaps) != 1:
        raise SystemExit(f"expected one e5 snapshot, found {len(snaps)}")
    for p in sorted(snaps[0].rglob("*")):
        if p.is_file():  # snapshot entries are symlinks into blobs/: resolve to the content file
            real = p.resolve()
            it = Item(f"models/multilingual-e5-small/{p.relative_to(snaps[0]).as_posix()}", path=real)
            it.local = f"hf-snapshot/{snaps[0].name}/{p.relative_to(snaps[0]).as_posix()}"
            items.append(it)
    if not any(i.key.endswith("README.md") and i.key.startswith("models/") for i in items):
        raise SystemExit("e5 model card (licence statement) missing")
    for it in items:
        if it.path is not None and not it.path.exists():
            raise SystemExit(f"missing local file: {it.path}")
        check_item(it)
    keys = [i.key for i in items]
    if len(keys) != len(set(keys)):
        raise SystemExit("duplicate keys")
    return items


def compute_hashes(items, workers=4):
    todo = [i for i in items if i.sha256 is None]
    with cf.ThreadPoolExecutor(workers) as ex:
        for it, h in zip(todo, ex.map(lambda i: sha256_file(i.path), todo)):
            it.sha256 = h


def make_registry(items):
    by = {i.key: i for i in items}
    reg = {"bucket": BUCKET, "prefix": PREFIX, "patients": {}, "shared": {}, "brats_regression": [], "rag": {}, "models": {}}
    for pid in PATIENTS:
        k = lambda pre: sorted(x for x in by if x.startswith(pre))
        reg["patients"][pid] = {
            "dicom_prefix": f"original-mri/remind/{pid}/dicom/",
            "dicom_file_count": len(k(f"original-mri/remind/{pid}/dicom/")),
            "converted_mri": k(f"converted-mri/remind/{pid}/"),
            "segmentation_masks": k(f"segmentation-masks/remind/{pid}/"),
            "viewer_cases": {ph: f"viewer-assets/cases/{pid}_{ph}.js" for ph in ("pre", "intra")},
            "imaging_stats": {ph: f"case-metadata/remind/{pid}/imaging-stats_{ph}.json" for ph in ("pre", "intra")},
            "case_record": f"case-metadata/remind/{pid}/case-record.json",
            "fact_sheet": f"rag-documents/level1-case-fact-sheets/{pid}.md",
        }
    reg["shared"] = {n: f"viewer-assets/shared/{n}" for n in SHARED_JS}
    reg["brats_regression"] = [f"viewer-assets/brats-regression/{n}" for n in BRATS_VIEWER]
    reg["rag"] = {"latest_pointer": "rag-index/LATEST", "version": RAG_VERSION,
                  "files": [f"rag-index/{RAG_VERSION}/{n}" for n in ("index.faiss", "chunks.jsonl", "index_info.json")],
                  "documents_manifest": "rag-documents/documents_manifest.json"}
    reg["models"] = {"multilingual-e5-small": sorted(x for x in by if x.startswith("models/"))}
    reg["original_atlas"] = sorted(x for x in by if x.startswith("original-atlas/"))
    for ref in [v for p in reg["patients"].values() for v in
                (p["converted_mri"] + p["segmentation_masks"] + list(p["viewer_cases"].values()) +
                 list(p["imaging_stats"].values()) + [p["case_record"], p["fact_sheet"]])] + \
            list(reg["shared"].values()) + reg["brats_regression"] + reg["rag"]["files"]:
        if ref not in by:
            raise SystemExit(f"registry references a key that is not in the upload set: {ref}")
    return reg


def plan():
    items = build_items()
    items.append(Item("README.txt", data=README_TXT.encode("utf-8")))
    items.append(Item("manifests/data-sources.md", data=DATA_SOURCES_MD.encode("utf-8")))
    compute_hashes(items)
    reg = make_registry(items)
    items.append(Item("manifests/case-registry.json", data=json.dumps(reg, indent=2, ensure_ascii=False).encode("utf-8")))
    items.append(Item("rag-index/LATEST", data=(RAG_VERSION + "\n").encode("utf-8")))
    upm = {"bucket": BUCKET, "prefix": PREFIX, "note": "manifest itself is not listed",
           "objects": [{"key": i.key, "size": i.size, "sha256": i.sha256, "local": i.local} for i in items]}
    items.append(Item("manifests/upload-manifest.json", data=json.dumps(upm, indent=2, ensure_ascii=False).encode("utf-8")))
    return items, reg, upm


def top(key):
    return key.split("/")[0]


def dry_run(items, q_lines, q_ok):
    out = [f"# CaseLens upload DRY RUN (no AWS call). target s3://{BUCKET}/{PREFIX}",
           f"# generated {time.strftime('%Y-%m-%d %H:%M:%S')}", "", "## quote_only inspection (chunks.jsonl, files)"] + q_lines
    out.append("RESULT: " + ("no quote_only content found" if q_ok else "QUOTE_ONLY CONTENT FOUND, upload blocked"))
    out += ["", "## totals by top-level folder (count, bytes)"]
    tot = {}
    for i in items:
        c, s = tot.get(top(i.key), (0, 0))
        tot[top(i.key)] = (c + 1, s + i.size)
    for k, (c, s) in sorted(tot.items()):
        out.append(f"{k:24s} {c:6d} {s:14d}")
    out.append(f"{'TOTAL':24s} {len(items):6d} {sum(i.size for i in items):14d}")
    out += ["", "## excluded (never read): data/sartaj data/brisc_review data/BraTS2024 outputs/ .venv .backups *.pem .env* ~/.aws *.ipynb *.pdf 사진/ 제출파일/ caches",
            "", "## key<TAB>size<TAB>sha256<TAB>local source"]
    out += [f"{PREFIX}{i.key}\t{i.size}\t{i.sha256}\t{i.local}" for i in sorted(items, key=lambda x: x.key)]
    (TASK_DIR / "upload-dryrun.txt").write_text("\n".join(out) + "\n", encoding="utf-8")


class Denied(Exception):
    pass


def client():
    import boto3
    return boto3.Session(region_name=REGION).client("s3")


def guard(key):
    if not key.startswith(PREFIX) or ".." in key.split("/"):
        raise SystemExit(f"refusing key outside prefix: {key}")


def wrap(fn, action, key):
    from botocore.exceptions import ClientError
    try:
        return fn()
    except ClientError as e:
        code = e.response.get("Error", {}).get("Code", "")
        if code in ("AccessDenied", "403", "AllAccessDisabled", "AccessDeniedException"):
            raise Denied(f"{action} s3://{BUCKET}/{key}: {code}")
        raise


def list_prefix(s3):
    res = {}
    token = None
    while True:
        kw = {"Bucket": BUCKET, "Prefix": PREFIX}
        if token:
            kw["ContinuationToken"] = token
        r = wrap(lambda: s3.list_objects_v2(**kw), "s3:ListBucket", PREFIX)
        for o in r.get("Contents", []):
            res[o["Key"]] = o["Size"]
        if not r.get("IsTruncated"):
            return res
        token = r["NextContinuationToken"]


def upload(items):
    from boto3.s3.transfer import TransferConfig
    s3 = client()
    existing = list_prefix(s3)
    cfg = TransferConfig(multipart_threshold=64 * 1024 * 1024, multipart_chunksize=32 * 1024 * 1024, max_concurrency=4)
    log = {"uploaded": [], "skipped": [], "denied": None}
    order = [i for i in items if i.key not in ("manifests/upload-manifest.json", "rag-index/LATEST")]
    order += [i for i in items if i.key in ("rag-index/LATEST", "manifests/upload-manifest.json")]

    def one(it):
        full = PREFIX + it.key
        guard(full)
        if existing.get(full) == it.size and it.size > 0 and it.key not in ("rag-index/LATEST",) and not it.key.startswith("manifests/"):
            head = wrap(lambda: s3.head_object(Bucket=BUCKET, Key=full), "s3:GetObject(head)", full)
            if head.get("Metadata", {}).get("sha256") == it.sha256:
                return ("skipped", it.key)
        meta = {"sha256": it.sha256}
        if it.data is not None:
            wrap(lambda: s3.put_object(Bucket=BUCKET, Key=full, Body=it.data, Metadata=meta), "s3:PutObject", full)
        else:
            wrap(lambda: s3.upload_file(str(it.path), BUCKET, full, ExtraArgs={"Metadata": meta}, Config=cfg), "s3:PutObject", full)
        return ("uploaded", it.key)

    t0 = time.time()
    # data objects in parallel, the last two (LATEST, manifest) after everything else
    head, tail = order[:-2], order[-2:]
    try:
        with cf.ThreadPoolExecutor(8) as ex:
            for n, (st, k) in enumerate(ex.map(one, head), 1):
                log[st].append(k)
                if n % 200 == 0:
                    print(f"{n}/{len(order)} {time.time()-t0:.0f}s", flush=True)
        for it in tail:
            st, k = one(it)
            log[st].append(k)
    except Denied as e:
        log["denied"] = str(e)
    log["seconds"] = round(time.time() - t0, 1)
    (TASK_DIR / "upload-log.json").write_text(json.dumps(log, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({k: (len(v) if isinstance(v, list) else v) for k, v in log.items()}))
    if log["denied"]:
        print("DENIED:", log["denied"])
        sys.exit(3)


def verify(items, upm_local, reg_local):
    s3 = client()
    listed = list_prefix(s3)
    want = {PREFIX + i.key: i for i in items}
    res = {"missing": [], "size_mismatch": [], "sha_mismatch": [], "extra_in_prefix": [], "checked": 0, "denied": None}
    res["extra_in_prefix"] = sorted(k for k in listed if k not in want)
    for k, i in want.items():
        if k not in listed:
            res["missing"].append(k)
        elif listed[k] != i.size:
            res["size_mismatch"].append((k, listed[k], i.size))

    def hash_remote(k):
        guard(k)
        body = wrap(lambda: s3.get_object(Bucket=BUCKET, Key=k), "s3:GetObject", k)["Body"]
        h = hashlib.sha256()
        for block in iter(lambda: body.read(8 * 1024 * 1024), b""):
            h.update(block)
        return k, h.hexdigest()

    try:
        ks = [k for k in want if k in listed]
        with cf.ThreadPoolExecutor(8) as ex:
            for k, h in ex.map(hash_remote, ks):
                res["checked"] += 1
                if h != want[k].sha256:
                    res["sha_mismatch"].append(k)
        # manifests as stored in S3 vs local, and registry keys vs manifest
        s3_man = json.loads(wrap(lambda: s3.get_object(Bucket=BUCKET, Key=PREFIX + "manifests/upload-manifest.json"),
                                 "s3:GetObject", "manifests/upload-manifest.json")["Body"].read())
        s3_reg = json.loads(wrap(lambda: s3.get_object(Bucket=BUCKET, Key=PREFIX + "manifests/case-registry.json"),
                                 "s3:GetObject", "manifests/case-registry.json")["Body"].read())
        res["s3_manifest_equals_local"] = s3_man == upm_local
        res["s3_registry_equals_local"] = s3_reg == reg_local
        man_keys = {o["key"] for o in s3_man["objects"]}
        refs = []

        def walk(x):
            if isinstance(x, str):
                refs.append(x)
            elif isinstance(x, dict):
                [walk(v) for v in x.values()]
            elif isinstance(x, list):
                [walk(v) for v in x]
        walk({k: v for k, v in s3_reg.items() if k not in ("bucket", "prefix")})
        res["registry_refs"] = len(refs)
        res["registry_refs_not_in_manifest"] = sorted(r for r in refs if "/" in r and r not in man_keys
                                                      and not r.endswith("/"))
        latest = wrap(lambda: s3.get_object(Bucket=BUCKET, Key=PREFIX + "rag-index/LATEST"), "s3:GetObject", "LATEST")["Body"].read().decode().strip()
        res["latest_points_to_existing_version"] = PREFIX + f"rag-index/{latest}/index.faiss" in listed
    except Denied as e:
        res["denied"] = str(e)
    res["listed_total"] = len(listed)
    res["listed_bytes"] = sum(listed.values())
    (TASK_DIR / "verify-result.json").write_text(json.dumps(res, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({k: (len(v) if isinstance(v, list) else v) for k, v in res.items()}))
    if res["denied"]:
        sys.exit(3)


def main():
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--dry-run", action="store_true")
    g.add_argument("--upload", action="store_true")
    g.add_argument("--verify", action="store_true")
    a = ap.parse_args()
    q_lines, q_ok = inspect_quote_only()
    items, reg, upm = plan()
    if a.dry_run:
        dry_run(items, q_lines, q_ok)
        print("\n".join(q_lines))
        print(f"items={len(items)} bytes={sum(i.size for i in items)}")
    elif not q_ok:
        raise SystemExit("quote_only content found; refusing to upload")
    elif a.upload:
        upload(items)
    else:
        verify(items, upm, reg)


if __name__ == "__main__":
    main()
