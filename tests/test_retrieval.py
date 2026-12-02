"""Retrieval filters (level and case id), quote-only handling, chunking and helpers.
Filter tests use a fake embedder: no model download. One smoke test uses the real local model."""
import json

import pytest

from caselens_rag import DOCS_DIR, build, facts
from caselens_rag.chunker import chunk_markdown, split_text
from caselens_rag.embed import FakeEmbedder
from caselens_rag.helpers import get_segmentation_labels, get_tumor_statistics
from caselens_rag.retrieve import MAX_TOP_K, Retriever, allowed, patient_id
from caselens_rag.store import VectorStore

PATIENTS = ("ReMIND-013", "ReMIND-066", "ReMIND-110")
QUERIES = ["IDH 변이 상태", "진단과 WHO 등급", "tumor location", "잔존 종양 부피", "생존 기간", "MGMT methylation", "scanner Siemens",
           "ReMIND residual tumor definition", "glioma grading guideline"]


def _meta(doc_id, level, case_ids, **kw):
    m = {"doc_id": doc_id, "level": level, "doc_type": "guideline", "title": doc_id, "source_url": "https://example.org/" + doc_id,
         "doi": "10.0/x", "licence": "CC BY 4.0", "licence_verified": True, "quote_only": False, "case_ids": case_ids,
         "language": "en", "retrieved_at": "2026-01-01", "file": doc_id + ".md"}
    m.update(kw)
    return m


def _write_doc(root, level, doc_id, md, case_ids=(), **kw):
    d = root / f"level{level}"
    d.mkdir(parents=True, exist_ok=True)
    (d / f"{doc_id}.md").write_text(md, encoding="utf-8")
    (d / f"{doc_id}.meta.json").write_text(json.dumps(_meta(doc_id, level, list(case_ids), **kw)), encoding="utf-8")


@pytest.fixture(scope="module")
def synth(tmp_path_factory):
    root = tmp_path_factory.mktemp("docs")
    facts.write_all(out_dir=root)  # real fact sheets for the three patients
    _write_doc(root, 2, "paper", "# Paper\n\n## Segmentation\nThe residual tumor segmentation is made on intraoperative MRI. " * 3)
    _write_doc(root, 3, "guide", "# Guide\n\n## Grading\nIDH-mutant astrocytoma is graded by histology and CDKN2A/B status. " * 3)
    sources = [
        {"id": "paper", "policy": "full_text"}, {"id": "guide", "policy": "full_text"},
        {"id": "quoted", "level": 3, "title": "Quoted", "doi": "10.0/q", "source_url": "https://example.org/q", "licence": "unverified",
         "licence_verified": False, "policy": "quote_only",
         "quote_snippets": [{"text": "IDH quote " + "x" * 280, "locator": "p1", "citation": "Quoted et al. 2021"}]},
    ]
    store = build.build_index(FakeEmbedder(), docs_dir=root, out_dir=root / "index", sources=sources)
    return Retriever(store, FakeEmbedder()), root


@pytest.fixture(scope="module")
def real_docs_retriever(tmp_path_factory):
    """Fake embedder over the real committed documents (no model needed)."""
    out = tmp_path_factory.mktemp("idx")
    store = build.build_index(FakeEmbedder(), docs_dir=DOCS_DIR, out_dir=out)
    return Retriever(store, FakeEmbedder())


def test_case_query_never_returns_another_patients_fact_sheet(real_docs_retriever):
    r = real_docs_retriever
    for p in PATIENTS:
        for q in QUERIES:
            for h in r.search_case_documents(q, p, top_k=8):
                if h["level"] == 1:
                    assert h["case_ids"] == [p], (p, q, h["chunk_id"])
                    assert h["chunk_id"].startswith(f"L1-{p}#")


def test_query_for_each_case_returns_that_cases_level1(real_docs_retriever):
    for p in PATIENTS:
        hits = real_docs_retriever.search_case_documents("IDH 변이 상태 진단", p, top_k=8)
        assert any(h["level"] == 1 and h["case_ids"] == [p] for h in hits)
        assert not any(h["level"] == 1 and p not in h["case_ids"] for h in hits)


def test_viewer_case_id_with_timepoint_maps_to_patient(real_docs_retriever):
    a = real_docs_retriever.search_case_documents("진단", "ReMIND-013_pre", 8)
    b = real_docs_retriever.search_case_documents("진단", "ReMIND-013_intra", 8)
    c = real_docs_retriever.search_case_documents("진단", "ReMIND-013", 8)
    assert [h["chunk_id"] for h in a] == [h["chunk_id"] for h in b] == [h["chunk_id"] for h in c]


def test_no_case_id_returns_no_level1(real_docs_retriever):
    hits = real_docs_retriever.search_case_documents("IDH 변이 상태", None, 8)
    assert hits and all(h["level"] == 2 for h in hits)


def test_unknown_or_malformed_case_id(real_docs_retriever):
    # a well-formed id without a fact sheet gets no level 1 chunk at all
    hits = real_docs_retriever.search_case_documents("IDH 변이 상태", "ReMIND-999", 8)
    assert all(h["level"] == 2 for h in hits)
    for bad in ("ReMIND-013; DROP", "../ReMIND-013", "013", "ReMIND-013_post", ""):
        with pytest.raises(ValueError):
            real_docs_retriever.search_case_documents("x", bad, 3)


def test_literature_search_never_returns_level1(real_docs_retriever):
    for q in QUERIES + ["ReMIND-013 사례 사실표 IDH 변이"]:
        hits = real_docs_retriever.search_medical_literature(q, top_k=8)
        assert hits and all(h["level"] in (2, 3) for h in hits)
        assert not any(h["case_ids"] for h in hits)


def test_case_search_excludes_level3(synth):
    r, _ = synth
    hits = r.search_case_documents("IDH-mutant astrocytoma grading", "ReMIND-013", 8)
    assert hits and {h["level"] for h in hits} <= {1, 2}


def test_levels_are_all_present_in_the_synthetic_index(synth):
    r, _ = synth
    assert {c["level"] for c in r.store.chunks} == {1, 2, 3}
    assert {c["case_ids"][0] for c in r.store.chunks if c["level"] == 1} == set(PATIENTS)


def test_quote_only_text_is_cut_to_300_chars_and_has_citation(synth):
    r, _ = synth
    hits = r.search_medical_literature("IDH quote", top_k=8)
    quoted = [h for h in hits if h["doc_id"] == "quoted"]
    assert quoted and all(h["quote_only"] and len(h["text"]) <= 300 for h in quoted)
    stored = next(c for c in r.store.chunks if c["doc_id"] == "quoted")
    assert len(stored["text"]) > 300 and "Quoted et al. 2021" in stored["text"]  # the store is not mutated by the cut


def test_top_k_is_capped_and_validated(synth):
    r, _ = synth
    assert len(r.search_medical_literature("grading", top_k=50)) <= MAX_TOP_K
    assert len(r.search_case_documents("진단", "ReMIND-013", top_k=2)) == 2
    for bad in (0, -1, True, "3", 2.5):
        with pytest.raises(ValueError):
            r.search_medical_literature("grading", top_k=bad)
    with pytest.raises(ValueError):
        r.search_medical_literature("   ", top_k=3)


def test_results_are_copies(synth):
    r, _ = synth
    h = r.search_case_documents("진단", "ReMIND-013", 1)[0]
    h["case_ids"].append("ReMIND-066")
    h["text"] = "changed"
    again = r.search_case_documents("진단", "ReMIND-013", 1)[0]
    assert again["case_ids"] == ["ReMIND-013"] and again["text"] != "changed"


def test_allowed_rule_directly():
    l1 = {"level": 1, "case_ids": ["ReMIND-013"]}
    assert allowed(l1, {1, 2}, "ReMIND-013")
    assert not allowed(l1, {1, 2}, "ReMIND-066")
    assert not allowed(l1, {1, 2}, None)
    assert not allowed(l1, {2, 3}, "ReMIND-013")
    assert not allowed({"level": 1, "case_ids": []}, {1}, "ReMIND-013")
    assert allowed({"level": 3, "case_ids": []}, {2, 3}, None)
    assert not allowed({"level": 3, "case_ids": []}, {1, 2}, "ReMIND-013")


def test_patient_id_parsing():
    assert patient_id("ReMIND-013_pre") == "ReMIND-013" and patient_id(None) is None
    with pytest.raises(ValueError):
        patient_id("ReMIND-13")


def test_store_round_trip(synth):
    r, root = synth
    loaded = VectorStore.load(root / "index")
    assert len(loaded) == len(r.store) and loaded.chunks[0] == r.store.chunks[0]
    r2 = Retriever(loaded, FakeEmbedder())
    assert [h["chunk_id"] for h in r2.search_case_documents("진단", "ReMIND-066", 5)] == \
           [h["chunk_id"] for h in r.search_case_documents("진단", "ReMIND-066", 5)]


# ---- build-time checks
def test_build_rejects_level1_without_single_case_id(tmp_path):
    _write_doc(tmp_path, 1, "bad", "# x\n\ntext", case_ids=["ReMIND-013", "ReMIND-066"])
    with pytest.raises(ValueError, match="exactly one patient"):
        build.collect_chunks(tmp_path, sources=[])


def test_build_rejects_level2_with_case_ids(tmp_path):
    _write_doc(tmp_path, 2, "bad", "# x\n\ntext", case_ids=["ReMIND-013"])
    with pytest.raises(ValueError, match="case_ids must be empty"):
        build.collect_chunks(tmp_path, sources=[])


def test_build_refuses_full_text_of_quote_only_document(tmp_path):
    _write_doc(tmp_path, 3, "restricted", "# x\n\ntext")
    with pytest.raises(ValueError, match="full text must not be stored"):
        build.collect_chunks(tmp_path, sources=[{"id": "restricted", "policy": "quote_only", "level": 3, "quote_snippets": []}])


def test_build_rejects_long_or_uncited_snippets(tmp_path):
    base = {"id": "q", "level": 3, "title": "t", "doi": "d", "source_url": "u", "licence": "l", "licence_verified": False, "policy": "quote_only"}
    with pytest.raises(ValueError, match="longer than"):
        build.collect_chunks(tmp_path, sources=[{**base, "quote_snippets": [{"text": "x" * 301, "citation": "c"}]}])
    with pytest.raises(ValueError, match="needs text and citation"):
        build.collect_chunks(tmp_path, sources=[{**base, "quote_snippets": [{"text": "x", "citation": ""}]}])


def test_committed_documents_follow_policy():
    sources = {s["id"]: s for s in build.load_sources()}
    stored = {p.name.removesuffix(".meta.json") for lv in (2, 3) for p in (DOCS_DIR / f"level{lv}").glob("*.meta.json")}
    for sid, s in sources.items():
        if s["policy"] == "full_text":
            assert sid in stored, sid
            assert s["licence_verified"] and s["licence"].startswith("CC BY") and "NC" not in s["licence"]
        else:
            assert sid not in stored, f"{sid} must not be stored in full"
    for lv in (1, 2, 3):
        for p in (DOCS_DIR / f"level{lv}").glob("*.meta.json"):
            m = json.loads(p.read_text(encoding="utf-8"))
            assert m["level"] == lv and m["source_url"] and m["licence"] and "case_ids" in m


# ---- chunker
def test_chunker_sizes_and_overlap():
    text = ("문장 하나입니다. " * 200).strip()
    parts = split_text(text)
    assert len(parts) > 1 and all(len(p) <= 800 for p in parts)
    assert parts[0][-40:].strip()[:20] in parts[1]  # overlap
    md = "# T\n\n## A\nshort a\n\n## B\nshort b"
    assert chunk_markdown(md, one_per_section=True) == ["A\nshort a", "B\nshort b"]
    assert chunk_markdown(md, prefix="P ")[0].startswith("P A")


# ---- helpers from verified imaging metadata
def test_tumor_statistics_come_from_exporter_metadata():
    s = get_tumor_statistics("ReMIND-013_pre")
    tumor = s["entries"][0]["labels"]["tumor"]
    assert tumor["volume_ml"] == pytest.approx(35.26, abs=0.01)
    assert tumor["header_hemisphere"] == "left"
    both = get_tumor_statistics("ReMIND-013")
    assert [e["timepoint"] for e in both["entries"]] == ["pre", "intra"]
    assert both["entries"][1]["labels"]["residual"]["volume_ml"] == pytest.approx(4.21, abs=0.01)


def test_tumor_statistics_match_native_voxel_counts():
    """1 mm grid: exported volume (mL) equals the NIfTI segmentation voxel count / 1000 (013)."""
    seg = json.loads((DOCS_DIR.parent / "data/ReMIND/nifti/ReMIND-013/seg_labels.json").read_text())
    s = get_tumor_statistics("ReMIND-013_pre")["entries"][0]["labels"]["tumor"]["volume_ml"]
    assert s == pytest.approx(seg["preop_seg_tumor"]["voxel_counts"]["1"] / 1000, abs=0.01)


def test_segmentation_labels_for_each_patient():
    for p in PATIENTS:
        out = get_segmentation_labels(p)
        pre, intra = out["entries"]
        assert {"tumor", "cerebrum"} <= set(pre["labels"]) and set(intra["labels"]) == {"residual"}
        assert pre["labels"]["tumor"]["tcia_label_names"] == {"1": "Glioma"}
        assert intra["labels"]["residual"]["tcia_label_names"] == {"1": "Residual tumor"}
        assert all(v["meaning_ko"] for e in out["entries"] for v in e["labels"].values())
        assert out["meaning_source"]["level"] == 2
    assert get_segmentation_labels("ReMIND-066_pre")["entries"][0]["labels"]["tumor"]["source_file"] == "preop_seg_tumor_T2ref.nii.gz"
    assert "ventricles" not in get_segmentation_labels("ReMIND-110_pre")["entries"][0]["labels"]


def test_helpers_reject_bad_ids():
    for bad in ("ReMIND-013_post", "../x", "ReMIND-999_pre", "013"):
        with pytest.raises((ValueError, FileNotFoundError)):
            get_tumor_statistics(bad)


# ---- real model smoke test [V]
def test_real_model_smoke():
    if not (DOCS_DIR / "index" / "index.faiss").is_file():
        pytest.skip("index not built: python -m caselens_rag.build")
    r = Retriever.from_disk()
    top = r.search_case_documents("IDH 변이 상태", "ReMIND-013", 3)
    assert any(h["level"] == 1 and h["case_ids"] == ["ReMIND-013"] for h in top)
    assert not any(h["level"] == 1 and h["case_ids"] != ["ReMIND-013"] for h in top)
    paper = r.search_case_documents("ReMIND residual tumor definition", "ReMIND-013", 5)
    assert any(h["level"] == 2 for h in paper)
    other = r.search_case_documents("IDH 변이 상태", "ReMIND-110", 8)
    assert all(h["case_ids"] == ["ReMIND-110"] for h in other if h["level"] == 1)
