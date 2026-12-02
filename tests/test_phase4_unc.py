"""Phase 4: 불확실성 지표, 영향도 민감도, 가상 앙상블, 분할 지표 테스트."""
import math
import numpy as np
import pytest
from scipy import ndimage as ndi

from neuropath3d.approach import Path
from neuropath3d.prop.geometry import PathSamples, MaskIndex, metrics_for
from neuropath3d.prop.local_unc import UncContext, local_metrics, member_variation, tube_voxels, sdf_volume
from neuropath3d.prop.sensitivity import influence_table, sensitivity, depth_and_length, contribution_volume
from neuropath3d.prop.synthetic import synthetic_ensemble, seg_from_group_probs
from neuropath3d.prop.perturb import perturb_seg
from neuropath3d.unc.maps import binary_entropy, error_probability, mutual_information, ensemble_variance
from neuropath3d import seg_metrics as sm
from test_phase4_core import case_with_labels
from test_synthetic import make_case


def soft_prob(mask, sigma=1.5):
    return ndi.gaussian_filter(mask.astype(np.float32), sigma)


# ---------- 불확실성 지도 ----------
def test_entropy_and_error_probability_basics():
    assert abs(binary_entropy(0.5) - 1.0) < 1e-5 and binary_entropy(0.0) < 1e-4 and binary_entropy(1.0) < 1e-4
    assert abs(error_probability(0.8) - 0.2) < 1e-6 and abs(error_probability(0.3) - 0.3) < 1e-6


def test_mutual_information_zero_when_members_agree_and_positive_when_not():
    same = [np.full((3, 3, 3), 0.7, np.float32)] * 4
    assert float(mutual_information(same).max()) < 1e-5
    diff = [np.full((3, 3, 3), v, np.float32) for v in (0.1, 0.9, 0.1, 0.9)]
    assert float(mutual_information(diff).min()) > 0.3 and float(ensemble_variance(diff).min()) > 0.1


# ---------- 가상 앙상블 ----------
def test_synthetic_ensemble_shapes_and_nesting():
    c = case_with_labels()
    e = synthetic_ensemble(c, K=3, bias_mm=1.0, member_mm=0.7, seed=0)
    assert len(e["members"]) == 3 and set(e["P"]) == {"WT", "TC", "ET", "RC"}
    pred = c.with_seg(e["pred_seg"])
    assert (pred.group_mask("ET") & ~pred.group_mask("TC")).sum() == 0
    assert 0.5 < sm.dice(pred.group_mask("TC"), c.group_mask("TC")) <= 1.0
    e2 = synthetic_ensemble(c, K=3, bias_mm=1.0, member_mm=0.7, seed=0)
    assert np.array_equal(e["pred_seg"], e2["pred_seg"])


def test_seg_from_group_probs_nesting_enforced():
    P = {g: np.zeros((4, 4, 4), np.float32) for g in ("WT", "TC", "ET", "RC")}
    P["ET"][1, 1, 1] = 0.9                         # WT, TC에는 없지만 ET만 있는 복셀
    out = seg_from_group_probs(P)
    assert out[1, 1, 1] == 3                       # ET가 TC와 WT를 포함하게 됨


# ---------- 분할 지표 ----------
def test_dice_hd95_and_friends():
    a = np.zeros((20, 20, 20), bool); a[5:15, 5:15, 5:15] = True
    b = np.zeros_like(a); b[6:16, 5:15, 5:15] = True          # 1복셀 이동
    assert abs(sm.dice(a, a) - 1) < 1e-12
    assert abs(sm.dice(a, b) - 0.9) < 1e-12
    assert sm.dice(np.zeros_like(a), np.zeros_like(a)) == 1.0 and sm.dice(a, np.zeros_like(a)) == 0.0
    assert math.isnan(sm.hd95(a, np.zeros_like(a), np.ones(3)))
    assert sm.hd95(a, a, np.ones(3)) == 0.0 and 0.9 <= sm.hd95(a, b, np.ones(3)) <= 1.5
    assert abs(sm.precision(b, a) - 0.9) < 1e-12 and abs(sm.recall(b, a) - 0.9) < 1e-12
    assert abs(sm.volume_error_ml(b, a, np.ones(3))) < 1e-12


# ---------- 경로 튜브, 국소 지표 ----------
def test_tube_voxels_distances():
    c = make_case()
    p = Path("x", np.array([40.0, 0, 0]), np.array([20.0, 0, 0]))
    v = tube_voxels(c, p, 3.0)
    w = c.vox2world(v)
    assert len(v) > 0
    # 선분(40~20)에서 3 mm 이내
    dy = np.hypot(w[:, 1], w[:, 2])
    assert (dy <= 3.0 + 1e-6).all() and w[:, 0].min() >= 20 - 3.0 - 1e-6 and w[:, 0].max() <= 40 + 3.0 + 1e-6
    assert len(v) < 25 * 30 * 1.0 + 800                          # 대략 원기둥 부피 (파이 r^2 L ≈ 570) 근처


def test_local_metrics_known_uncertainty():
    c = case_with_labels()
    P = soft_prob(c.group_mask("TC"), 1.2)
    ctx = UncContext(c, P)
    # 경계에서만 불확실성이 높은 지도를 직접 지정: U=1이면 경계 껍질이 1, 껍질 밖은 0
    U = np.where(np.abs(ctx.sdf) <= 3.0, 1.0, 0.0).astype(np.float32)
    ctx2 = UncContext(c, P, U=U)
    p = Path("x", np.array([40.0, 0, 0]), np.array([20.0, 0, 0]))
    m = local_metrics(ctx2, p, r=3.0, w=3.0, rho=3.0, tau_u=0.5)
    assert abs(m["U_path"] - 1.0) < 1e-6 and abs(m["F_hi"] - 1.0) < 1e-6 and m["n_shell_vox"] > 0
    assert m["U_contact"] > 0.2                                    # 접촉 지점 주변은 경계라서 높음
    # 껍질 밖으로만 지나가는 경로: 껍질이 비어 NaN
    far = Path("f", np.array([-30.0, 30, 0]), np.array([-30.0, 20, 0]))
    mf = local_metrics(ctx2, far, r=2.0, w=3.0)
    assert math.isnan(mf["U_path"]) and math.isnan(mf["U_contact"]) and mf["n_shell_vox"] == 0
    assert ctx2.U_bnd(3.0) == 1.0 and ctx2.U_glob < 1.0


def test_member_variation():
    c = case_with_labels()
    base = c.group_mask("TC")
    members = [ndi.binary_dilation(base, iterations=k) if k else base for k in (0, 1, 2)]
    p = Path("x", np.array([40.0, 0, 0]), np.array([20.0, 0, 0]))
    v = member_variation(c, members, [p])["x"]
    assert v["contact_rate"] == 1.0 and v["d_range"] > 1.0 and v["d_std"] > 0.5 and v["l_range"] > 1.0
    same = member_variation(c, [base, base.copy()], [p])["x"]
    assert same["d_std"] == 0 and same["l_range"] == 0


def test_sdf_volume_far_value_and_sign():
    m = np.zeros((40, 40, 40), bool); m[15:25, 15:25, 15:25] = True
    s = sdf_volume(m, np.ones(3), margin_mm=5)
    assert (s[m] < 0).all() and s[0, 0, 0] == 99.0 and abs(s[15, 20, 20] + 0.5) < 1e-6


# ---------- 영향도: 해석적 계산 = 실제로 뒤집어 다시 계산 ----------
def brute_force_flip(ps, mask, ijk):
    m2 = mask.copy()
    m2[tuple(ijk)] = ~m2[tuple(ijk)]
    return depth_and_length(ps.inside(m2), ps.ds, ps.path.length)


def test_influence_matches_brute_force_flip():
    c = case_with_labels()
    mask = c.group_mask("TC")
    for ent in ([40.0, 0, 0], [20.0, 30, 10], [0.0, 0, 30]):
        p = Path("p", np.array(ent, float), np.array([20.0, 0, 0]))
        ps = PathSamples(c, p)
        tab, d0, l0 = influence_table(ps, mask)
        assert len(tab) > 10
        for r in tab.sample(min(12, len(tab)), random_state=0).itertuples():
            d1, l1 = brute_force_flip(ps, mask, (r.i, r.j, r.k))
            assert abs((d1 - d0) - r.g_d) < 1e-9 and abs((l1 - l0) - r.g_l) < 1e-9


def test_influence_for_boundary_voxel_is_one_sample_scale():
    c = case_with_labels()
    mask = c.group_mask("TC")
    p = Path("p", np.array([40.0, 0, 0]), np.array([20.0, 0, 0]))
    tab, d0, l0 = influence_table(PathSamples(c, p), mask)
    edge = tab[tab["inside"]].sort_values("i", ascending=False).iloc[0]       # 경로가 처음 닿는 복셀
    assert edge["g_d"] > 0 and abs(edge["g_l"] + 2 * 0.5) < 0.6             # 한 복셀 = 샘플 약 2개 = 약 1 mm


def test_sensitivity_zero_when_probabilities_are_certain():
    c = case_with_labels()
    mask = c.group_mask("TC")
    P = mask.astype(np.float32)                       # 완전히 확신: q = 0
    s = sdf_volume(mask, c.spacing)
    p = Path("p", np.array([40.0, 0, 0]), np.array([20.0, 0, 0]))
    out, tab, pt = sensitivity(c, PathSamples(c, p), mask, P, s, w=3.0, patch=3)
    assert out["S_d_vox"] == 0 and out["S_l_vox"] == 0 and out["S_d_patch"] == 0 and out["S_l_patch"] == 0


def test_sensitivity_increases_with_uncertainty_and_matches_manual_variance():
    c = case_with_labels()
    mask = c.group_mask("TC")
    s = sdf_volume(mask, c.spacing)
    p = Path("p", np.array([40.0, 0, 0]), np.array([20.0, 0, 0]))
    ps = PathSamples(c, p)
    out_lo, _, _ = sensitivity(c, ps, mask, soft_prob(mask, 0.6), s, w=3.0)
    out_hi, tab, pt = sensitivity(c, ps, mask, soft_prob(mask, 2.0), s, w=3.0)
    assert out_hi["S_d_vox"] > out_lo["S_d_vox"] > 0
    # 직접 계산한 분산과 일치
    q = error_probability(soft_prob(mask, 2.0))
    sh = tab[tab["shell"]]
    manual = math.sqrt(float(np.sum(sh["g_d"] ** 2 * q[sh["i"], sh["j"], sh["k"]] * (1 - q[sh["i"], sh["j"], sh["k"]]))))
    assert abs(manual - out_hi["S_d_vox"]) < 1e-9
    # 기여도 합은 1
    assert abs(tab["c_d"].sum() - 1.0) < 1e-9 and abs(pt["c_d"].sum() - 1.0) < 1e-9


def test_patch_influence_matches_brute_force_toggle():
    c = case_with_labels()
    mask = c.group_mask("TC")
    s = sdf_volume(mask, c.spacing)
    P = soft_prob(mask, 1.5)
    p = Path("p", np.array([40.0, 0, 0]), np.array([20.0, 0, 0]))
    ps = PathSamples(c, p)
    out, tab, pt = sensitivity(c, ps, mask, P, s, w=3.0, patch=3)
    d0, l0 = depth_and_length(ps.inside(mask), ps.ds, p.length)
    r = pt.sort_values("c_d", ascending=False).iloc[0]
    # 같은 패치 안의 껍질 복셀 중 경로가 지나는 것을 모두 뒤집어 확인
    sh = tab[tab["shell"]]
    sel = sh[(sh["i"] // 3 == r.pi) & (sh["j"] // 3 == r.pj) & (sh["k"] // 3 == r.pk)]
    m2 = mask.copy()
    m2[sel["i"].to_numpy(), sel["j"].to_numpy(), sel["k"].to_numpy()] ^= True
    d1, l1 = depth_and_length(ps.inside(m2), ps.ds, p.length)
    assert abs((d1 - d0) - r.g_d) < 1e-9 and abs((l1 - l0) - r.g_l) < 1e-9


def test_contribution_volume_places_values():
    c = case_with_labels()
    mask = c.group_mask("TC")
    s = sdf_volume(mask, c.spacing)
    p = Path("p", np.array([40.0, 0, 0]), np.array([20.0, 0, 0]))
    out, tab, pt = sensitivity(c, PathSamples(c, p), mask, soft_prob(mask, 1.5), s)
    vol = contribution_volume(mask.shape, tab, "c_d")
    assert abs(vol.sum() - tab["c_d"].sum()) < 1e-4 and vol.shape == mask.shape


# ---------- 실제 오차의 패치별 기여 (비순환 검증) ----------
def test_error_attribution_finds_the_patch_that_drives_depth_error():
    from neuropath3d.prop.sensitivity import error_attribution, attribution_agreement
    c = case_with_labels()
    gt = c.group_mask("TC")
    pred = ndi.binary_dilation(gt, iterations=2)                        # 예측이 경계를 2 mm 더 바깥으로 잡음
    p = Path("p", np.array([40.0, 0, 0]), np.array([20.0, 0, 0]))
    ps = PathSamples(c, p)
    attr = error_attribution(ps, pred, gt, patch=3)
    assert len(attr) >= 1
    # 모든 패치를 다 고치면 정답과 같은 d, l이 되어야 한다(패치별 변화의 합 = 전체 오차, 이 합성 사례에서는 겹침이 없음)
    d_gt, l_gt = depth_and_length(ps.inside(gt), ps.ds, p.length)
    d_pr, l_pr = depth_and_length(ps.inside(pred), ps.ds, p.length)
    assert abs(attr["dd"].sum() - (d_gt - d_pr)) < 1e-9 and abs(attr["dl"].sum() - (l_gt - l_pr)) < 1e-9
    # 예측 마스크 기준 민감도 기여도와의 일치
    P = soft_prob(pred, 1.5)
    s = sdf_volume(pred, c.spacing)
    _, _, pt = sensitivity(c, ps, pred, P, s, w=4.0, patch=3)
    ag = attribution_agreement(pt, attr, "d")
    assert ag["n_patches"] >= 1 and ag["top1_in_top3"] == 1.0
