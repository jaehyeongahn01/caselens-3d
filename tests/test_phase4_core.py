"""Phase 4 핵심 코드 테스트(교란, 경로 집합, Mode A, 통계)."""
import math
import numpy as np
import pandas as pd
import pytest
from scipy import ndimage as ndi

from neuropath3d.approach import Path
from neuropath3d.metrics import DistanceCache, path_metrics
from neuropath3d.prop.geometry import PathSamples, MaskIndex, metrics_for, path_metrics_many
from neuropath3d.prop.perturb import perturb_seg, sdf, standard_perturbations
from neuropath3d.prop.pathset import make_pathset
from neuropath3d.prop.modeA import mode_a_table
from neuropath3d.prop import stats
from test_synthetic import make_case


def case_with_labels():
    """구 모양 종양에 라벨 3(ET) 중심, 라벨 2(부종) 바깥 껍질을 둔 합성 케이스."""
    c = make_case()
    n = c.seg.shape[0]
    g = np.indices(c.seg.shape).astype(float) - 50
    r = np.sqrt(((g - np.array([20, 0, 0])[:, None, None, None]) ** 2).sum(0))
    seg = np.zeros(c.seg.shape, np.int8)
    seg[r <= 14] = 2
    seg[r <= 8] = 3
    seg[r <= 3] = 1
    return c.with_seg(seg)


# ---------- 교란 ----------
def _radius(mask):
    return (mask.sum() * 3 / (4 * np.pi)) ** (1 / 3)


def test_shift_dilates_and_erodes_groups_by_amount():
    c = case_with_labels()
    for g in ("TC", "WT"):
        r0 = _radius(c.group_mask(g))
        d = c.with_seg(perturb_seg(c.seg, c.spacing, "shift", 1.0)).group_mask(g)
        e = c.with_seg(perturb_seg(c.seg, c.spacing, "shift", -1.0)).group_mask(g)
        assert abs(_radius(d) - (r0 + 1)) < 0.5, g
        assert abs(_radius(e) - (r0 - 1)) < 0.5, g


def test_nesting_is_preserved_after_perturbation():
    c = case_with_labels()
    for kind, amt, seed in (("shift", 1.0, 0), ("jitter", 2.0, 1), ("smooth", 1.5, 0)):
        c2 = c.with_seg(perturb_seg(c.seg, c.spacing, kind, amt, seed=seed))
        et, tc, wt = c2.group_mask("ET"), c2.group_mask("TC"), c2.group_mask("WT")
        assert (et & ~tc).sum() == 0 and (tc & ~wt).sum() == 0


def test_perturbation_labels_do_not_overlap_and_keep_dtype():
    c = case_with_labels()
    for kind, amt in (("shift", 1.0), ("jitter", 1.0), ("smooth", 1.0)):
        out = perturb_seg(c.seg, c.spacing, kind, amt, seed=1)
        assert out.dtype == np.int8 and out.shape == c.seg.shape
        assert set(np.unique(out)) <= {0, 1, 2, 3, 4}


def test_jitter_is_deterministic_per_seed_and_differs_across_seeds():
    c = case_with_labels()
    a = perturb_seg(c.seg, c.spacing, "jitter", 1.0, seed=3)
    b = perturb_seg(c.seg, c.spacing, "jitter", 1.0, seed=3)
    d = perturb_seg(c.seg, c.spacing, "jitter", 1.0, seed=4)
    assert np.array_equal(a, b) and not np.array_equal(a, d)


def test_jitter_magnitude_scales_with_amount():
    c = case_with_labels()
    base = c.group_mask("TC")
    def change(a):
        m = c.with_seg(perturb_seg(c.seg, c.spacing, "jitter", a, seed=0)).group_mask("TC")
        return (m != base).sum()
    assert change(0.5) < change(1.0) < change(2.0)


def test_empty_seg_is_returned_unchanged():
    out = perturb_seg(np.zeros((10, 10, 10), np.int8), np.ones(3), "jitter", 1.0)
    assert not out.any()


def test_sdf_sign_and_zero_level():
    m = np.zeros((20, 20, 20), bool); m[5:15, 5:15, 5:15] = True
    s = sdf(m, np.ones(3))
    assert (s[m] < 0).all() and (s[~m] > 0).all()
    assert abs(s[5, 10, 10] - (-0.5)) < 1e-6 and abs(s[4, 10, 10] - 0.5) < 1e-6


def test_standard_perturbations_catalog():
    ids = [i for i, *_ in standard_perturbations()]
    assert len(ids) == len(set(ids)) and "shift+1.0" in ids and "smooth1.0" in ids


# ---------- 빠른 기하 계산 = 거리 변환 계산 ----------
def test_fast_geometry_matches_edt_geometry():
    c = case_with_labels()
    cache = DistanceCache(c)
    rng = np.random.RandomState(0)
    for _ in range(6):
        d = rng.randn(3); d /= np.linalg.norm(d)
        from neuropath3d.approach import entry_from_direction
        tg = np.array([20.0, 0, 0])
        p = Path("r", entry_from_direction(c, tg, d), tg)
        slow = path_metrics(c, cache, p, groups=("TC", "WT", "ET", "NETC", "RC"))
        fast = path_metrics_many(c, [p], ("TC", "WT", "ET", "NETC", "RC"))["r"]
        for g in slow:
            s, f = slow[g], fast[g]
            assert s["contact"] == f["contact"] and s["present"] == f["present"]
            assert abs(s["traversal_mm"] - f["traversal_mm"]) < 1e-9
            if s["contact"]:
                assert abs(s["depth_mm"] - f["depth_mm"]) < 1e-9
            elif math.isfinite(s["min_distance_mm"]):
                assert abs(s["min_distance_mm"] - f["min_distance_mm"]) < 0.5      # 보간 방식 차이


def test_min_distance_for_non_touching_path():
    c = case_with_labels()
    p = Path("y", np.array([0.0, 40, 0]), np.array([0.0, 20, 0]))
    m = path_metrics_many(c, [p], ("ET",))["y"]["ET"]
    assert not m["contact"] and abs(m["min_distance_mm"] - (math.hypot(20, 20) - 8)) < 1.0


# ---------- 경로 집합 ----------
def test_pathset_is_deterministic_and_contains_presets():
    c = case_with_labels()
    a, ra = make_pathset(c, "TC", n_select=8, n_candidates=120)
    b, rb = make_pathset(c, "TC", n_select=8, n_candidates=120)
    assert ra["status"] == "ok" and [p.name for p in a][:3] == ["A", "B", "C"]
    assert len(a) == 3 + 8
    for p, q in zip(a, b):
        assert p.name == q.name and np.allclose(p.entry, q.entry)
    # 모든 경로가 같은 목표점으로 끝남
    assert all(np.allclose(p.target, a[0].target) for p in a)


def test_pathset_limits_path_length():
    c = case_with_labels()
    paths, info = make_pathset(c, "TC", n_select=8, n_candidates=120, max_ratio=1.5, include_presets=False)
    assert all(p.length <= 1.5 * info["shortest_straight_depth_mm"] + 1e-6 for p in paths)


def test_pathset_reports_undefined_target():
    c = case_with_labels()
    empty = c.with_seg(np.zeros_like(c.seg))
    paths, info = make_pathset(empty, "TC")
    assert paths is None and info["status"] == "target_undefined"


# ---------- Mode A ----------
def test_mode_a_zero_error_for_gt_and_expected_error_for_shift():
    c = case_with_labels()
    paths, _ = make_pathset(c, "TC", n_select=4, n_candidates=80)
    masks = {"GT": c.seg, "dil1": perturb_seg(c.seg, c.spacing, "shift", 1.0), "same": c.seg.copy()}
    t = mode_a_table(c, paths, masks, groups=("TC", "RC"))
    gt = t[t["mask"] == "GT"]
    assert (gt["e_traversal_mm"] == 0).all() and (gt["contact_flip"] == "none").all()
    assert (t[t["mask"] == "same"]["e_traversal_mm"] == 0).all()
    d = t[(t["mask"] == "dil1") & (t["group"] == "TC")]
    assert (d["e_depth_mm"].dropna() <= 0).all()                      # 팽창하면 더 일찍 접촉
    assert 0.4 < d["e_depth_mm"].abs().median() < 1.8
    assert (d["e_traversal_mm"] > 0).all()
    assert t[t["group"] == "RC"]["gt_present"].eq(False).all()         # RC가 없는 케이스: 오차 계산에서 접촉 없음 처리


def test_mode_a_contact_flip_labels():
    c = case_with_labels()
    p = Path("x", np.array([40.0, 0, 0]), np.array([20.0, 0, 0]))
    empty = np.zeros_like(c.seg)
    t = mode_a_table(c, [p], {"GT": c.seg, "empty": empty}, groups=("TC",))
    r = t[t["mask"] == "empty"].iloc[0]
    assert r["contact_flip"] == "missed" and math.isnan(r["e_depth_mm"]) and r["e_traversal_mm"] < 0
    t2 = mode_a_table(c.with_seg(empty), [p], {"GT": empty, "full": c.seg}, groups=("TC",))
    assert t2[t2["mask"] == "full"].iloc[0]["contact_flip"] == "added"


def test_mode_a_requires_gt():
    c = case_with_labels()
    with pytest.raises(ValueError):
        mode_a_table(c, [], {"x": c.seg})


# ---------- 통계 ----------
def test_auroc_basic():
    assert stats.auroc([1, 2, 3, 4], [0, 0, 1, 1]) == 1.0
    assert stats.auroc([4, 3, 2, 1], [0, 0, 1, 1]) == 0.0
    assert abs(stats.auroc([1, 1, 1, 1], [0, 1, 0, 1]) - 0.5) < 1e-12
    assert math.isnan(stats.auroc([1, 2], [1, 1]))


def test_cluster_bootstrap_ci_covers_true_median():
    rng = np.random.RandomState(0)
    rows = []
    for p in range(60):
        shift = rng.randn() * 0.3                      # 환자 효과(군집 상관)
        for _ in range(10):
            rows.append(dict(patient=f"{p:03d}", v=2.0 + shift + rng.randn() * 0.2))
    df = pd.DataFrame(rows)
    est, lo, hi, n = stats.quantile_ci(df, "v", 0.5, B=400, seed=1)
    assert lo < 2.0 < hi and n > 300 and lo < est < hi


def test_cluster_ci_is_wider_than_naive_when_clusters_correlate():
    rng = np.random.RandomState(1)
    rows = [dict(patient=p, v=rng.randn() + 5 * (p % 7)) for p in range(40) for _ in range(5)]
    df = pd.DataFrame(rows)
    _, lo, hi, _ = stats.quantile_ci(df, "v", 0.5, B=300)
    se_naive = df["v"].std() / np.sqrt(len(df))
    assert (hi - lo) > 3.92 * se_naive                       # 군집을 무시한 CI보다 넓어야 함


def test_delta_auroc_paired_ci_detects_better_score():
    rng = np.random.RandomState(2)
    rows = []
    for p in range(50):
        for _ in range(8):
            y = rng.rand() < 0.4
            rows.append(dict(patient=p, y=y, good=y * 1.5 + rng.randn(), bad=rng.randn()))
    df = pd.DataFrame(rows)
    est, lo, hi, _ = stats.delta_auroc_ci(df, "good", "bad", "y", B=300)
    assert est > 0.2 and lo > 0
