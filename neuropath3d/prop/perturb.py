"""정답 분할 마스크를 교란해서 가상 예측을 만든다(모델 학습 전 Phase 4 개발용, 그리고 Exp 2a 노이즈 하한용).
모두 라벨별 부호 있는 거리(SDF)를 변위시키는 방식이라 라벨들이 서로 겹치지 않고 일관되게 변한다.

주의: 이 교란은 실제 평가자 간 차이나 실제 모델 오차를 대표한다고 주장하지 않는다."""
import numpy as np
from scipy import ndimage as ndi



def sdf(mask, spacing):
    """부호 있는 거리(mm). 안쪽은 음수, 바깥은 양수. 경계는 복셀 가장자리(중심에서 반 복셀 떨어진 곳)."""
    spacing = np.asarray(spacing, float)
    h = 0.5 * float(spacing.min())
    d_in = ndi.distance_transform_edt(mask, sampling=spacing)
    d_out = ndi.distance_transform_edt(~mask, sampling=spacing)
    return np.where(mask, -(d_in - h), d_out - h).astype(np.float32)


def _crop_bounds(seg, margin):
    nz = np.argwhere(seg > 0)
    lo = np.maximum(nz.min(0) - margin, 0)
    hi = np.minimum(nz.max(0) + margin + 1, seg.shape)
    return lo, hi


def smooth_noise(shape, spacing, corr_mm, seed):
    """공간적으로 상관된 표준정규 잡음 장(표준편차 1)."""
    rng = np.random.RandomState(seed)
    z = ndi.gaussian_filter(rng.randn(*shape).astype(np.float32), sigma=corr_mm / np.asarray(spacing, float))
    return z / max(float(z.std()), 1e-9)


GROUP_DEFS = (("WT", (1, 2, 3)), ("TC", (1, 3)), ("ET", (3,)), ("RC", (4,)))


def perturb_seg(seg, spacing, kind, amount=1.0, seed=0, corr_mm=4.0):
    """kind:
    'shift'  : 영역 경계를 amount mm만큼 바깥(+, 팽창) 또는 안쪽(-, 침식)으로 이동
    'jitter' : 경계를 공간적으로 상관된 무작위 변위(표준편차 amount mm, 상관 길이 corr_mm)로 이동
    'smooth' : 영역 지시함수를 가우시안(sigma = amount mm)으로 흐린 뒤 0.5에서 다시 이진화
    교란은 라벨이 아니라 WT, TC, ET, RC 영역에 적용한다(분할 모델이 영역 단위로 오차를 내는 방식과 비슷하게).
    같은 변위장을 모든 영역에 쓰고, 마지막에 포함 관계(ET 안에 TC 안에 WT)를 강제한 뒤 라벨로 되돌린다.
    반환: int8 분할(입력과 같은 크기)."""
    seg = np.asarray(seg)
    if not (seg > 0).any():
        return seg.astype(np.int8)
    spacing = np.asarray(spacing, float)
    vmin = float(spacing.min())
    reach = abs(amount) * (4.0 if kind in ("jitter", "smooth") else 1.0)
    margin = int(np.ceil((reach + 3.0) / vmin)) + 2
    lo, hi = _crop_bounds(seg, margin)
    sl = tuple(slice(a, b) for a, b in zip(lo, hi))
    crop = np.pad(seg[sl], 2)                                  # 가장자리 효과를 막는 여백
    if kind == "jitter":
        field = (amount * smooth_noise(crop.shape, spacing, corr_mm, seed)).astype(np.float32)
    elif kind == "shift":
        field = np.float32(amount)
    elif kind != "smooth":
        raise ValueError(f"알 수 없는 교란 종류: {kind}")
    new = {}
    for name, labs in GROUP_DEFS:
        m = np.isin(crop, labs)
        if not m.any():
            new[name] = np.zeros(crop.shape, bool)
        elif kind == "smooth":
            new[name] = ndi.gaussian_filter(m.astype(np.float32), sigma=amount / spacing) > 0.5
        else:
            new[name] = (sdf(m, spacing) - field) < 0
    et = new["ET"]
    tc = new["TC"] | et
    wt = new["WT"] | tc
    out = np.zeros(crop.shape, np.int8)
    out[wt] = 2
    out[tc] = 1
    out[et] = 3
    out[new["RC"] & ~wt] = 4
    full = np.zeros(seg.shape, np.int8)
    full[sl] = out[2:-2, 2:-2, 2:-2]
    return full


def standard_perturbations():
    """Exp 2a에서 쓰는 표준 교란 목록: (id, kind, amount, seed)."""
    items = []
    for a in (1.0, 2.0):
        items += [(f"shift+{a:.1f}", "shift", a, 0), (f"shift-{a:.1f}", "shift", -a, 0)]
    for a in (0.5, 1.0, 2.0):
        for s in range(3):
            items.append((f"jitter{a:.1f}_s{s}", "jitter", a, s))
    items.append(("smooth1.0", "smooth", 1.0, 0))
    return items
