"""분할 정확도 지표(실험 설계 문서 Exp 1). 모두 이진 마스크 두 개를 비교한다.
빈 마스크 규칙: 둘 다 비면 Dice=1, 한쪽만 비면 Dice=0. HD95는 한쪽이라도 비면 NaN(개수는 호출한 쪽에서 센다)."""
import numpy as np
from scipy import ndimage as ndi


def dice(pred, gt):
    p, g = np.asarray(pred, bool), np.asarray(gt, bool)
    sp, sg = int(p.sum()), int(g.sum())
    if sp == 0 and sg == 0:
        return 1.0
    return 2.0 * int((p & g).sum()) / (sp + sg)


def precision(pred, gt):
    p, g = np.asarray(pred, bool), np.asarray(gt, bool)
    return float((p & g).sum() / p.sum()) if p.any() else np.nan


def recall(pred, gt):
    p, g = np.asarray(pred, bool), np.asarray(gt, bool)
    return float((p & g).sum() / g.sum()) if g.any() else np.nan


def volume_error_ml(pred, gt, spacing):
    """(예측 부피 - 정답 부피) mL"""
    vox_ml = float(np.prod(spacing)) / 1000.0
    return (int(np.asarray(pred, bool).sum()) - int(np.asarray(gt, bool).sum())) * vox_ml


def _surface(mask):
    return mask & ~ndi.binary_erosion(mask, border_value=0)


def hd95(pred, gt, spacing):
    """양방향 표면 거리(mm)의 95번째 백분위."""
    p, g = np.asarray(pred, bool), np.asarray(gt, bool)
    if not p.any() or not g.any():
        return np.nan
    both = p | g
    nz = np.argwhere(both)
    lo, hi = np.maximum(nz.min(0) - 1, 0), np.minimum(nz.max(0) + 2, p.shape)
    sl = tuple(slice(a, b) for a, b in zip(lo, hi))
    p, g = p[sl], g[sl]
    sp, sg = _surface(p), _surface(g)
    d_to_g = ndi.distance_transform_edt(~sg, sampling=spacing)
    d_to_p = ndi.distance_transform_edt(~sp, sampling=spacing)
    d = np.concatenate([d_to_g[sp], d_to_p[sg]])
    return float(np.percentile(d, 95))
