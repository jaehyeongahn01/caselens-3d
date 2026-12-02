"""Phase 1.5 테스트: 환자 단위 분할, 뇌 마스크 독립성, 캐시 격리, 연구용 지표, 경로 파일."""
import json, math
import numpy as np
import pandas as pd
import pytest

from neuropath3d import OUT_ROOT, BRATS_ROOT
from neuropath3d.approach import Path, entry_from_direction, strict_target, shortest_straight_depth
from neuropath3d.metrics import DistanceCache, path_metrics, evaluate_path, mask_fingerprint
from neuropath3d.paths_io import save_paths, load_paths
from neuropath3d.splits import make_splits, verify_splits, patient_id
from test_synthetic import make_case

CASE_LIST = OUT_ROOT / "case_list.csv"


# ---------- 분할 ----------
def fake_case_list(n_patients=200, seed=0):
    rng = np.random.RandomState(seed)
    rows = []
    for p in range(n_patients):
        for t in range(1 + rng.randint(0, 4)):
            rc = rng.rand() < 0.8
            rows.append(dict(case=f"BraTS-GLI-{p:05d}-{100 + t}", vox_label1=int(rng.rand() < 0.4) * 10,
                             vox_label3=int(rng.rand() < 0.7) * 10, vox_label4=int(rc) * 100))
    return pd.DataFrame(rows)


def test_patient_id():
    assert patient_id("BraTS-GLI-00005-100") == "00005"
    with pytest.raises(ValueError):
        patient_id("weird")


def test_split_has_no_patient_leakage_and_covers_all():
    cl = fake_case_list()
    sp = make_splits(cl, seed=1)
    verify_splits(sp, cl)           # 문제가 있으면 AssertionError
    assert sp["n_patients"] == cl["case"].map(patient_id).nunique()
    # 같은 환자의 케이스는 항상 같은 분할
    by_patient = {}
    for c, s in sp["case_split"].items():
        by_patient.setdefault(patient_id(c), set()).add(s)
    assert all(len(v) == 1 for v in by_patient.values())


def test_split_is_deterministic_and_seed_dependent():
    cl = fake_case_list()
    a, b, c = make_splits(cl, seed=1), make_splits(cl, seed=1), make_splits(cl, seed=2)
    assert a["case_split"] == b["case_split"]
    assert a["case_split"] != c["case_split"]


def test_split_fractions_roughly_match():
    cl = fake_case_list(400)
    sp = make_splits(cl, seed=3)
    n = sp["n_patients"]
    assert abs(len(sp["test"]) / n - 0.15) < 0.03
    assert abs(len(sp["calib"]) / n - 0.15) < 0.03


def test_verify_detects_leakage():
    cl = fake_case_list(50)
    sp = make_splits(cl, seed=1)
    moved = sp["test"][0]
    sp["calib"].append(moved)       # 한 환자를 두 집합에 넣는다
    with pytest.raises(AssertionError):
        verify_splits(sp, cl)


@pytest.mark.skipif(not (OUT_ROOT / "splits" / "patient_splits.json").exists() or not CASE_LIST.exists(), reason="실제 분할 파일 없음")
def test_real_split_file_is_clean():
    cl = pd.read_csv(CASE_LIST)
    sp = json.loads((OUT_ROOT / "splits" / "patient_splits.json").read_text())
    verify_splits(sp, cl)
    assert sp["n_cases"] == len(cl) == 1350


# ---------- 뇌 마스크 독립성 ----------
def test_with_seg_keeps_brain_and_entry_points():
    c = make_case()
    seg2 = np.zeros_like(c.seg)                      # 예측이 완전히 달라져도
    c2 = c.with_seg(seg2)
    assert c2.brain is c.brain                       # 뇌 마스크를 그대로 공유
    tg = np.array([20.0, 0, 0])
    assert np.allclose(entry_from_direction(c, tg, [1, 0, 0]), entry_from_direction(c2, tg, [1, 0, 0]))
    assert shortest_straight_depth(c, tg, n=60) == shortest_straight_depth(c2, tg, n=60)


def test_with_seg_rejects_wrong_shape():
    c = make_case()
    with pytest.raises(ValueError):
        c.with_seg(np.zeros((3, 3, 3)))


@pytest.mark.skipif(not (BRATS_ROOT / "BraTS-GLI-02773-100").exists(), reason="BraTS 데이터 없음")
def test_real_case_brain_mask_does_not_depend_on_seg():
    from neuropath3d.case import load_case
    c = load_case("BraTS-GLI-02773-100")
    legacy = load_case("BraTS-GLI-02773-100", legacy_brain_from_seg=True)
    assert c.brain_version == "image_v1" and legacy.brain_version == "legacy_seg_union"
    assert (legacy.brain & ~c.brain).sum() == (legacy.seg > 0)[~c.brain].sum()   # 차이는 뇌 밖 종양 복셀뿐
    c2 = c.with_seg(np.zeros_like(c.seg))
    assert np.array_equal(c.brain, c2.brain)


# ---------- 캐시 격리, 결정성 ----------
def test_cache_does_not_mix_masks_with_same_key():
    c = make_case()
    cache = DistanceCache(c)
    m1 = c.seg == 3
    m2 = np.zeros_like(m1)
    m2[50:53, 50:53, 50:53] = True                  # 전혀 다른 위치의 작은 마스크
    d1 = cache.outside("same", m1)
    d2 = cache.outside("same", m2)                  # 이름이 같아도 다른 결과가 나와야 함
    assert not np.array_equal(d1, d2)
    assert mask_fingerprint(m1) != mask_fingerprint(m2)
    assert np.array_equal(cache.outside("same", m1), d1)          # 같은 마스크는 같은 결과(재사용)


def test_path_metrics_deterministic_and_zero_error_for_same_mask():
    c = make_case()
    cache = DistanceCache(c)
    p = Path("t", np.array([40.0, 0, 0]), np.array([20.0, 0, 0]))
    a = path_metrics(c, cache, p, groups=("TC", "WT"))
    b = path_metrics(c.with_seg(c.seg.copy()), cache, p, groups=("TC", "WT"))
    assert a == b


# ---------- 연구용 지표 ----------
def test_path_metrics_values_on_sphere():
    c = make_case()          # 종양: 중심 (20,0,0), 반지름 8 mm, 라벨 3(ET)
    cache = DistanceCache(c)
    p = Path("x", np.array([40.0, 0, 0]), np.array([20.0, 0, 0]))
    m = path_metrics(c, cache, p, groups=("TC", "ET", "RC", "WT"))
    assert m["TC"]["contact"] and abs(m["TC"]["depth_mm"] - 12) <= 1.0          # 진입 후 12 mm에서 접촉
    assert abs(m["TC"]["traversal_mm"] - 8) <= 1.5
    assert abs(m["TC"]["contact_point_mm"][0] - 28) <= 1.0                       # 접촉 위치 x ≈ 28
    assert m["TC"]["min_distance_mm"] == 0
    assert m["ET"] == m["TC"] or abs(m["ET"]["depth_mm"] - m["TC"]["depth_mm"]) < 1e-9   # 라벨 3만 있으므로 ET = TC
    assert m["RC"]["present"] is False and not m["RC"]["contact"] and math.isinf(m["RC"]["depth_mm"])


def test_rc_is_not_part_of_tumor_groups():
    c = make_case()
    seg = c.seg.copy()
    seg[0:5, 0:5, 0:5] = 4                           # 절제강 라벨만 추가
    c2 = c.with_seg(seg)
    assert not c2.group_mask("TC")[0:5, 0:5, 0:5].any()
    assert not c2.group_mask("WT")[0:5, 0:5, 0:5].any()
    assert c2.group_mask("RC")[0:5, 0:5, 0:5].all()


def test_one_voxel_dilation_shifts_first_contact_about_one_mm():
    from scipy import ndimage as ndi
    c = make_case()
    cache = DistanceCache(c)
    p = Path("x", np.array([40.0, 0, 0]), np.array([20.0, 0, 0]))
    base = path_metrics(c, cache, p, groups=("TC",))["TC"]
    dil = c.with_seg(np.where(ndi.binary_dilation(c.seg == 3), 3, 0))
    after = path_metrics(dil, cache, p, groups=("TC",))["TC"]
    assert 0.5 <= base["depth_mm"] - after["depth_mm"] <= 1.6                    # 팽창하면 더 일찍 닿음
    assert after["traversal_mm"] > base["traversal_mm"]


def test_missing_tumor_gives_no_contact_and_undefined_target():
    c = make_case()
    empty = c.with_seg(np.zeros_like(c.seg))
    m = path_metrics(empty, DistanceCache(empty), Path("x", np.array([40.0, 0, 0]), np.array([20.0, 0, 0])), groups=("TC",))["TC"]
    assert m["present"] is False and m["contact"] is False and math.isinf(m["depth_mm"])
    assert strict_target(empty, "TC") is None
    t = strict_target(c, "TC")
    assert np.linalg.norm(t - np.array([20.0, 0, 0])) < 1.5


def test_legacy_evaluate_path_still_works_on_same_cache():
    c = make_case()
    cache = DistanceCache(c)
    p = Path("x", np.array([40.0, 0, 0]), np.array([20.0, 0, 0]))
    r = evaluate_path(c, cache, p)
    assert abs(r["path_length_mm"] - 20) <= 1.0 and abs(r["healthy_traversal_mm"] - 12) <= 1.5


# ---------- 경로 파일 ----------
def test_paths_roundtrip(tmp_path):
    p1 = Path("A", np.array([40.0, 0, 0]), np.array([20.0, 0, 0]), "preset")
    p2 = Path("B", np.array([20.0, 40, 0]), np.array([20.0, 0, 0]), "angles")
    f = save_paths(tmp_path / "sub" / "paths.json", "case-x", [p1, p2], np.array([20.0, 0, 0]))
    doc, loaded = load_paths(f)
    assert doc["schema"] == "neuropath.paths.v1" and doc["brain_mask_version"] == "image_v1" and doc["mode"] == "A"
    assert [p.name for p in loaded] == ["A", "B"]
    for a, b in zip([p1, p2], loaded):
        assert np.allclose(a.entry, b.entry) and np.allclose(a.target, b.target) and a.origin == b.origin
    assert np.allclose(doc["paths"][1]["direction_from_target"], [0, 1, 0])


def test_load_rejects_unknown_schema(tmp_path):
    f = tmp_path / "bad.json"
    f.write_text(json.dumps({"schema": "other"}))
    with pytest.raises(ValueError):
        load_paths(f)


# ---------- 샘플 수의 부동소수점 안정성 ----------
def test_path_points_sample_count_is_stable_at_exact_multiples():
    from neuropath3d.metrics import path_points
    # 길이가 0.5 mm의 정수배인데 부동소수점으로 아주 조금 커진 경우에도 샘플 수가 늘지 않아야 한다
    e = np.array([0.0, 0, 0]); t = np.array([74.00000000000001, 0, 0])
    pts, ds = path_points(Path("x", e, t))
    assert len(pts) - 1 == 148 and abs(ds - 0.5) < 1e-9
