import io
import json

import pytest
from botocore.client import BaseClient
from botocore.response import StreamingBody
from botocore.stub import Stubber
import boto3

from caselens_config import load_settings
from caselens_storage import LocalStorage, S3Storage, StorageError, StorageKeyError, make_storage
from caselens_storage import sync as sync_cmd
from caselens_storage.layout import map_key, reverse_key

BUCKET, PREFIX = "bkt", "students/x/P2/"


def s3_settings(tmp_path, **extra):
    env = {"CASELENS_STORAGE_BACKEND": "s3", "CASELENS_S3_BUCKET": BUCKET, "CASELENS_S3_PREFIX": PREFIX,
           "CASELENS_CACHE_DIR": str(tmp_path / "cache")}
    env.update(extra)
    return load_settings(env)


@pytest.fixture
def s3(tmp_path):
    client = boto3.client("s3", region_name="ap-northeast-2", aws_access_key_id="x", aws_secret_access_key="y")
    with Stubber(client) as stub:
        yield S3Storage(s3_settings(tmp_path), client), stub, tmp_path


def body(data: bytes):
    return StreamingBody(io.BytesIO(data), len(data))


def test_layout_round_trip():
    pairs = {
        "viewer-assets/cases/ReMIND-013_pre.js": ("viewer", "ReMIND-013_pre.js"),
        "viewer-assets/shared/atlas.js": ("viewer", "atlas.js"),
        "viewer-assets/brats-regression/BraTS-GLI-02132-100.js": ("viewer", "BraTS-GLI-02132-100.js"),
        "converted-mri/remind/ReMIND-013/preop_T1ce.nii.gz": ("data", "ReMIND/nifti/ReMIND-013/preop_T1ce.nii.gz"),
        "segmentation-masks/remind/ReMIND-013/preop_seg_tumor.nii.gz": ("data", "ReMIND/nifti/ReMIND-013/preop_seg_tumor.nii.gz"),
        "original-mri/remind/ReMIND-013/dicom/a/b.dcm": ("data", "ReMIND/dicom/ReMIND-013/a/b.dcm"),
        "case-metadata/remind/ReMIND-013/imaging-stats_pre.json": ("data", "caselens/imaging/ReMIND-013_pre.json"),
        "case-metadata/source-tables/x.xlsx": ("data", "ReMIND/x.xlsx"),
        "rag-documents/documents_manifest.json": ("data", "documents/documents_manifest.json"),
        "rag-documents/level3-public-literature/eano-2021.md": ("docs", "level3/eano-2021.md"),
        "rag-index/v1/index.faiss": ("rag_index", "index.faiss"),
        "models/multilingual-e5-small/config.json": ("models", "multilingual-e5-small/config.json"),
    }
    for key, mapped in pairs.items():
        assert map_key(key) == mapped
        if not key.startswith("rag-index/"):
            assert reverse_key(*mapped) == key
    assert map_key("README.txt") is None and map_key("rag-index/LATEST") is None


@pytest.mark.parametrize("key", ["../x", "a/../b", "/abs", "a//b", "", "a\\b", "original-mri/remind/ReMIND-013/dicom/../../x"])
def test_bad_keys_rejected(key):
    with pytest.raises(StorageKeyError):
        map_key(key)


def test_local_storage_reads_repo_layout(tmp_path):
    st = LocalStorage(load_settings({"CASELENS_DATA_ROOT": str(tmp_path / "d"), "CASELENS_DOCS_DIR": str(tmp_path / "docs"),
                                     "CASELENS_VIEWER_ASSET_DIR": str(tmp_path / "v")}))
    (tmp_path / "v").mkdir()
    (tmp_path / "v" / "ReMIND-013_pre.js").write_bytes(b"js")
    (tmp_path / "docs" / "level1").mkdir(parents=True)
    (tmp_path / "docs" / "level1" / "ReMIND-013.md").write_text("md")
    assert st.exists("viewer-assets/cases/ReMIND-013_pre.js")
    assert st.read_bytes("viewer-assets/cases/ReMIND-013_pre.js") == b"js"
    assert st.open_local("rag-documents/level1-case-fact-sheets/ReMIND-013.md").read_text() == "md"
    assert not st.exists("viewer-assets/cases/nope.js") and not st.exists("README.txt")
    assert st.list("viewer-assets/") == ["viewer-assets/cases/ReMIND-013_pre.js"]
    with pytest.raises(StorageError):
        st.read_bytes("viewer-assets/cases/nope.js")
    with pytest.raises(StorageKeyError):
        st.read_bytes("../etc/passwd")
    assert st.sync().downloaded == []


def test_make_storage_selects_backend(tmp_path):
    assert isinstance(make_storage(load_settings({})), LocalStorage)
    client = boto3.client("s3", region_name="ap-northeast-2", aws_access_key_id="x", aws_secret_access_key="y")
    assert isinstance(make_storage(s3_settings(tmp_path), client), S3Storage)


def test_s3_prefix_is_enforced_and_keys_validated(s3):
    st, stub, _ = s3
    stub.add_response("get_object", {"Body": body(b"hi")}, {"Bucket": BUCKET, "Key": PREFIX + "README.txt"})
    assert st.read_bytes("README.txt") == b"hi"
    for bad in ("../other/x", "/abs"):
        with pytest.raises(StorageKeyError):
            st.read_bytes(bad)
    stub.assert_no_pending_responses()


def test_s3_exists_and_missing(s3):
    from botocore.exceptions import ClientError  # noqa: F401
    st, stub, _ = s3
    stub.add_response("head_object", {}, {"Bucket": BUCKET, "Key": PREFIX + "a"})
    stub.add_client_error("head_object", "404", "Not Found", 404, expected_params={"Bucket": BUCKET, "Key": PREFIX + "b"})
    stub.add_client_error("get_object", "NoSuchKey", "x", 404, expected_params={"Bucket": BUCKET, "Key": PREFIX + "c"})
    assert st.exists("a") and not st.exists("b")
    with pytest.raises(StorageError):
        st.read_bytes("c")


def test_s3_open_local_downloads_once_atomically(s3):
    st, stub, tmp = s3
    key = "viewer-assets/shared/atlas.js"
    stub.add_response("head_object", {"ETag": '"e1"', "ContentLength": 3}, {"Bucket": BUCKET, "Key": PREFIX + key})
    stub.add_response("get_object", {"Body": body(b"abc"), "ETag": '"e1"'}, {"Bucket": BUCKET, "Key": PREFIX + key})
    p = st.open_local(key)
    assert p == tmp / "cache" / "viewer-assets" / "atlas.js" and p.read_bytes() == b"abc"
    assert st.open_local(key) == p  # cached: no further S3 call (stubber would raise)
    assert not [f for f in p.parent.iterdir() if f.name.startswith(".dl-")]
    stub.assert_no_pending_responses()


def test_s3_failed_download_leaves_no_partial_file(s3):
    st, stub, tmp = s3
    key = "viewer-assets/shared/atlas.js"
    stub.add_response("head_object", {"ETag": '"e1"', "ContentLength": 3}, {"Bucket": BUCKET, "Key": PREFIX + key})
    stub.add_client_error("get_object", "InternalError", "boom", 500)
    with pytest.raises(Exception):
        st.open_local(key)
    d = tmp / "cache" / "viewer-assets"
    assert not d.exists() or list(d.iterdir()) == []


def _listing(*objs):
    return {"Contents": [{"Key": PREFIX + k, "ETag": e, "Size": n} for k, e, n in objs], "IsTruncated": False, "KeyCount": len(objs)}


def test_s3_sync_downloads_changed_skips_same_and_reports_unmapped(s3):
    st, stub, tmp = s3
    objs = [("viewer-assets/cases/ReMIND-013_pre.js", '"e1"', 2), ("viewer-assets/shared/atlas.js", '"e2"', 3), ("viewer-assets/README", '"e3"', 1)]
    for rnd in (1, 2):
        stub.add_response("list_objects_v2", _listing(*objs, ("viewer-assets/", '"d"', 0)), {"Bucket": BUCKET, "Prefix": PREFIX + "viewer-assets/"})
        if rnd == 1:
            for k, _, n in objs[:2]:
                stub.add_response("get_object", {"Body": body(b"x" * n), "ETag": "e"}, {"Bucket": BUCKET, "Key": PREFIX + k})
    r1 = st.sync("viewer-assets/")
    assert sorted(r1.downloaded) == [objs[0][0], objs[1][0]] and r1.unmapped == ["viewer-assets/README"] and r1.bytes == 5
    r2 = st.sync("viewer-assets/")
    assert r2.downloaded == [] and len(r2.skipped) == 2
    assert (tmp / "cache" / "viewer-assets" / "atlas.js").read_bytes() == b"xxx"
    stub.assert_no_pending_responses()


def test_s3_sync_redownloads_when_etag_changes(s3):
    st, stub, tmp = s3
    k = "viewer-assets/shared/atlas.js"
    for etag, data in (('"a"', b"1"), ('"b"', b"22")):
        stub.add_response("list_objects_v2", _listing((k, etag, len(data))), {"Bucket": BUCKET, "Prefix": PREFIX + "viewer-assets/"})
        stub.add_response("get_object", {"Body": body(data), "ETag": etag}, {"Bucket": BUCKET, "Key": PREFIX + k})
        st.sync("viewer-assets/")
    assert (tmp / "cache" / "viewer-assets" / "atlas.js").read_bytes() == b"22"
    assert json.loads((tmp / "cache" / ".s3meta" / (k + ".json")).read_text())["etag"] == '"b"'


def test_sync_command_uses_latest_rag_version(s3, capsys):
    st, stub, tmp = s3
    stub.add_response("get_object", {"Body": body(b"e5-v1\n")}, {"Bucket": BUCKET, "Key": PREFIX + "rag-index/LATEST"})
    stub.add_response("list_objects_v2", _listing(("rag-index/e5-v1/index.faiss", '"f"', 2)), {"Bucket": BUCKET, "Prefix": PREFIX + "rag-index/e5-v1/"})
    stub.add_response("get_object", {"Body": body(b"ix"), "ETag": '"f"'}, {"Bucket": BUCKET, "Key": PREFIX + "rag-index/e5-v1/index.faiss"})
    assert sync_cmd.main(["--only", "rag-index"], storage=st) == 0
    assert (tmp / "cache" / "caselens_docs" / "index" / "index.faiss").read_bytes() == b"ix"
    assert "rag-index: downloaded=1" in capsys.readouterr().out


def test_sync_command_rejects_unknown_subset_and_local_backend(capsys):
    assert sync_cmd.main(["--only", "everything"]) == 2
    assert sync_cmd.main([]) == 2  # default settings use the local backend
