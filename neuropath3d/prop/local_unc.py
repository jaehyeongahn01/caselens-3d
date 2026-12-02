"""경로별 국소 불확실성 지표(실험 설계 문서 3.2절). 전부 정답 마스크 없이 계산한다.

U_glob   : 팽창된 예측 영역 안 U 평균
U_bnd(w) : 경계 껍질(|SDF| <= w) 안 U 평균
U_path   : 경로 튜브(반경 r) ∩ 경계 껍질 안 U 평균
U_contact: 첫 접촉 위치 주변 반경 rho 구 안 U 평균
F_hi     : 튜브 ∩ 껍질 안에서 U > tau_u인 복셀 비율
sigma/range: 여러 마스크에서 접촉 깊이와 통과 길이의 변동"""
import math
import numpy as np
from ..case import Case
from ..unc.maps import binary_entropy
from .geometry import MaskIndex, PathSamples, metrics_for
from .perturb import sdf


def sdf_volume(mask, spacing, margin_mm=12.0, far=99.0):
    """전체 크기의 SDF(mm). 마스크 주변 margin_mm 밖은 far로 채운다(계산 속도를 위해 크롭 영역에서만 계산)."""
    out = np.full(mask.shape, far, np.float32)
    if not mask.any():
        return out
    spacing = np.asarray(spacing, float)
    pad = int(np.ceil(margin_mm / float(spacing.min()))) + 2
    nz = np.argwhere(mask)
    lo, hi = np.maximum(nz.min(0) - pad, 0), np.minimum(nz.max(0) + pad + 1, mask.shape)
    sl = tuple(slice(a, b) for a, b in zip(lo, hi))
    out[sl] = sdf(np.pad(mask[sl], 1), spacing)[1:-1, 1:-1, 1:-1]
    return out


class UncContext:
    """한 케이스, 한 라벨 그룹의 확률 P와 불확실성 지도 U를 묶고 경계 거리를 미리 계산해 둔다."""
    def __init__(self, case: Case, P, U=None):
        self.case = case
        self.P = np.asarray(P, np.float32)
        self.Mhat = self.P > 0.5
        self.U = binary_entropy(self.P) if U is None else np.asarray(U, np.float32)
        self.sdf = sdf_volume(self.Mhat, case.spacing)
        self.index = MaskIndex(case, self.Mhat)

    @property
    def U_glob(self):
        m = self.sdf <= 5.0
        return float(self.U[m].mean()) if m.any() else math.nan

    def U_bnd(self, w=3.0):
        m = np.abs(self.sdf) <= w
        return float(self.U[m].mean()) if m.any() else math.nan


def tube_voxels(case: Case, path, r_mm):
    """경로 선분에서 r_mm 이내인 복셀 좌표 (N,3)."""
    e, t = np.asarray(path.entry, float), np.asarray(path.target, float)
    v = case.world2vox(np.array([e, t]))
    pad = r_mm / float(case.spacing.min()) + 2
    shape = np.array(case.seg.shape)
    lo = np.maximum(np.floor(v.min(0) - pad), 0).astype(int)
    hi = np.minimum(np.ceil(v.max(0) + pad) + 1, shape).astype(int)
    grid = np.stack(np.meshgrid(*[np.arange(a, b) for a, b in zip(lo, hi)], indexing="ij"), -1).reshape(-1, 3)
    w = case.vox2world(grid)
    u = t - e
    s = np.clip(((w - e) @ u) / float(u @ u), 0.0, 1.0)
    dist = np.linalg.norm(w - (e + s[:, None] * u), axis=1)
    return grid[dist <= r_mm]


def local_metrics(ctx: UncContext, path, r=4.0, w=3.0, rho=5.0, tau_u=0.5, samples=None):
    """경로 하나의 국소 불확실성 지표. 접촉이 없으면 U_contact는 NaN, 껍질이 비면 U_path와 F_hi는 NaN."""
    vox = tube_voxels(ctx.case, path, r)
    idx = tuple(vox.T)
    shell = np.abs(ctx.sdf[idx]) <= w
    U = ctx.U[idx][shell]
    out = dict(U_path=float(U.mean()) if shell.any() else math.nan,
               F_hi=float((U > tau_u).mean()) if shell.any() else math.nan,
               n_shell_vox=int(shell.sum()))
    ps = samples or PathSamples(ctx.case, path)
    m = metrics_for(ctx.index, ps)
    if m["contact"]:
        c = np.asarray(m["contact_point_mm"])
        cv = ctx.case.world2vox(c[None])[0]
        pad = int(np.ceil(rho / float(ctx.case.spacing.min()))) + 1
        lo = np.maximum(np.floor(cv - pad), 0).astype(int)
        hi = np.minimum(np.ceil(cv + pad) + 1, ctx.U.shape).astype(int)
        grid = np.stack(np.meshgrid(*[np.arange(a, b) for a, b in zip(lo, hi)], indexing="ij"), -1).reshape(-1, 3)
        d = np.linalg.norm(ctx.case.vox2world(grid) - c, axis=1)
        sel = grid[d <= rho]
        out["U_contact"] = float(ctx.U[tuple(sel.T)].mean()) if len(sel) else math.nan
    else:
        out["U_contact"] = math.nan
    return out


def member_variation(case: Case, member_masks, paths, samples=None):
    """여러 마스크(bool, 같은 라벨 그룹)에서 경로별 접촉 깊이, 통과 길이의 평균, 표준편차(ddof=1), 범위.
    깊이는 접촉한 멤버만으로 계산하고, 접촉 멤버가 2개 미만이면 표준편차는 NaN."""
    idxs = [MaskIndex(case, m) for m in member_masks]
    out = {}
    for p in paths:
        ps = samples[p.name] if samples is not None else PathSamples(case, p)
        ms = [metrics_for(ix, ps) for ix in idxs]
        d = np.array([m["depth_mm"] for m in ms if m["contact"]], float)
        l = np.array([m["traversal_mm"] for m in ms], float)
        out[p.name] = dict(
            d_mean=float(d.mean()) if len(d) else math.nan,
            d_std=float(d.std(ddof=1)) if len(d) > 1 else math.nan,
            d_range=float(d.max() - d.min()) if len(d) else math.nan,
            l_mean=float(l.mean()), l_std=float(l.std(ddof=1)) if len(l) > 1 else math.nan,
            l_range=float(l.max() - l.min()),
            contact_rate=float(np.mean([m["contact"] for m in ms])))
    return out
