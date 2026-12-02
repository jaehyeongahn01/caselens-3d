"""영향도 기반 경로별 민감도 지표(실험 설계 문서 3.3절). 델타 방법식 1차 근사이며, 유효성은 실험에서 검증할 가설이다.

복셀 x를 뒤집었을 때 지표가 바뀌는 양 g_m(x) = m(뒤집은 마스크) - m(마스크).
모델이 보는 오류 확률 q(x) = min(P, 1-P)를 쓰고 뒤집기가 독립이라고 가정하면
  V_m = sum_x g_m(x)^2 * q(x) * (1 - q(x)),  S_m = sqrt(V_m)
오류가 공간적으로 상관되므로 패치 버전(패치 안의 경계 복셀을 한꺼번에 뒤집음)도 같이 계산한다.

지표 m: d(첫 접촉 깊이), l(통과 길이). 접촉이 없을 때 d는 경로 길이로 제한(cap)한다.
최소 거리(delta)의 영향도는 아직 구현하지 않았다. 목표점이 TC 안에 있으면 delta_TC는 항상 0이라 1차 평가에는 필요 없다."""
import math
import numpy as np
import pandas as pd
from ..case import Case
from ..unc.maps import error_probability
from .geometry import PathSamples


def depth_and_length(inside, ds, L):
    hit = bool(inside.any())
    d = float(np.argmax(inside) * ds) if hit else float(L)
    return d, float(inside.sum() * ds)


def path_voxel_groups(ps: PathSamples):
    """경로가 지나는 복셀별 샘플 번호: {선형 복셀 인덱스: 샘플 번호 배열}"""
    ok = np.where(ps.ok)[0]
    if len(ok) == 0:
        return {}
    lin = ps.lin[ok]
    order = np.argsort(lin, kind="stable")
    ls, so = lin[order], ok[order]
    cuts = np.flatnonzero(np.diff(ls)) + 1
    return dict(zip(ls[np.r_[0, cuts]].tolist(), np.split(so, cuts)))


def influence_table(ps: PathSamples, mask):
    """경로가 지나는 복셀마다 그 복셀 하나를 뒤집었을 때의 g_d, g_l. 반환: (표, d0, l0)."""
    inside = ps.inside(mask)
    L = ps.path.length
    d0, l0 = depth_and_length(inside, ps.ds, L)
    rows = []
    for lin, samp in path_voxel_groups(ps).items():
        ins = inside.copy()
        ins[samp] = ~ins[samp]
        d1, l1 = depth_and_length(ins, ps.ds, L)
        i, j, k = np.unravel_index(lin, ps.shape)
        rows.append(dict(i=int(i), j=int(j), k=int(k), n_samples=len(samp), inside=bool(inside[samp[0]]), g_d=d1 - d0, g_l=l1 - l0))
    return pd.DataFrame(rows), d0, l0


def sensitivity(case: Case, ps: PathSamples, mask, P, sdf, w=3.0, patch=3):
    """한 경로의 S_d, S_l (복셀 버전과 패치 버전)과 기여도 표.
    mask: 예측 마스크(P>0.5), P: 그룹 확률, sdf: mask의 부호 있는 거리(mm), w: 경계 껍질 폭(mm), patch: 패치 한 변(복셀)."""
    q = error_probability(P)
    tab, d0, l0 = influence_table(ps, mask)
    out = dict(d0=d0, l0=l0, S_d_vox=0.0, S_l_vox=0.0, S_d_patch=0.0, S_l_patch=0.0, n_path_voxels=len(tab))
    if tab.empty:
        return out, tab, pd.DataFrame()
    idx = (tab["i"].to_numpy(), tab["j"].to_numpy(), tab["k"].to_numpy())
    tab["q"] = q[idx]
    tab["shell"] = np.abs(sdf[idx]) <= w
    sh = tab[tab["shell"]]
    qv = sh["q"].to_numpy()
    Vd = float(np.sum(sh["g_d"].to_numpy() ** 2 * qv * (1 - qv)))
    Vl = float(np.sum(sh["g_l"].to_numpy() ** 2 * qv * (1 - qv)))
    out["S_d_vox"], out["S_l_vox"] = math.sqrt(Vd), math.sqrt(Vl)
    tab["c_d"] = np.where(tab["shell"], tab["g_d"] ** 2 * tab["q"] * (1 - tab["q"]) / Vd, 0.0) if Vd > 0 else 0.0
    tab["c_l"] = np.where(tab["shell"], tab["g_l"] ** 2 * tab["q"] * (1 - tab["q"]) / Vl, 0.0) if Vl > 0 else 0.0

    # 패치 버전: 패치 안 경계 껍질 복셀 중 경로가 지나는 것을 한꺼번에 뒤집는다
    inside = ps.inside(mask)
    L = ps.path.length
    groups = path_voxel_groups(ps)
    patches = {}
    for r in sh.itertuples():
        patches.setdefault((r.i // patch, r.j // patch, r.k // patch), []).append(np.ravel_multi_index((r.i, r.j, r.k), ps.shape))
    prow = []
    for (pi, pj, pk), lins in patches.items():
        ins = inside.copy()
        for lin in lins:
            s = groups[lin]
            ins[s] = ~ins[s]
        d1, l1 = depth_and_length(ins, ps.ds, L)
        sl = tuple(slice(p * patch, (p + 1) * patch) for p in (pi, pj, pk))
        blk_shell = np.abs(sdf[sl]) <= w
        qbar = float(q[sl][blk_shell].mean()) if blk_shell.any() else 0.0
        prow.append(dict(pi=pi, pj=pj, pk=pk, n_path_voxels=len(lins), g_d=d1 - d0, g_l=l1 - l0, qbar=qbar))
    pt = pd.DataFrame(prow)
    if not pt.empty:
        vd = float(np.sum(pt["g_d"] ** 2 * pt["qbar"] * (1 - pt["qbar"])))
        vl = float(np.sum(pt["g_l"] ** 2 * pt["qbar"] * (1 - pt["qbar"])))
        out["S_d_patch"], out["S_l_patch"] = math.sqrt(vd), math.sqrt(vl)
        pt["c_d"] = pt["g_d"] ** 2 * pt["qbar"] * (1 - pt["qbar"]) / vd if vd > 0 else 0.0
        pt["c_l"] = pt["g_l"] ** 2 * pt["qbar"] * (1 - pt["qbar"]) / vl if vl > 0 else 0.0
    return out, tab, pt


def contribution_volume(shape, tab, col="c_d"):
    """복셀 단위 기여도 표를 3D 볼륨으로(시각화용)."""
    vol = np.zeros(shape, np.float32)
    if len(tab):
        vol[tab["i"].to_numpy(), tab["j"].to_numpy(), tab["k"].to_numpy()] = tab[col].to_numpy(np.float32)
    return vol


def error_attribution(ps: PathSamples, pred, gt, patch=3):
    """실제 오차의 패치별 기여(정답이 있을 때만 계산).
    경로 위에서 pred와 gt가 다른 복셀을 패치 단위로 gt 쪽으로 바꿨을 때 d, l이 얼마나 변하는지.
    반환: DataFrame(pi, pj, pk, dd, dl) = 그 패치만 고쳤을 때의 (d, l) 변화.
    영향도 g_m은 예측 마스크 안에서 복셀을 뒤집는 가상의 양이고, 이 함수는 실제 정답과의 차이를 쓰므로
    영향도 기반 기여도(c_d, c_l)가 실제 오차의 원인을 맞히는지 비순환적으로 검증할 수 있다."""
    ip, ig = ps.inside(pred), ps.inside(gt)
    L = ps.path.length
    d0, l0 = depth_and_length(ip, ps.ds, L)
    patches = {}
    for lin, samp in path_voxel_groups(ps).items():
        if ip[samp[0]] != ig[samp[0]]:
            i, j, k = np.unravel_index(lin, ps.shape)
            patches.setdefault((int(i) // patch, int(j) // patch, int(k) // patch), []).append(samp)
    rows = []
    for (pi, pj, pk), ss in patches.items():
        ins = ip.copy()
        for s in ss:
            ins[s] = ig[s]
        d1, l1 = depth_and_length(ins, ps.ds, L)
        rows.append(dict(pi=pi, pj=pj, pk=pk, dd=d1 - d0, dl=l1 - l0))
    return pd.DataFrame(rows, columns=["pi", "pj", "pk", "dd", "dl"])


def attribution_agreement(pt, attr, metric="d"):
    """예측 기여도(pt의 c_d 또는 c_l)와 실제 오차 기여(attr의 |dd| 또는 |dl|)의 일치.
    두 표에 나온 패치의 합집합에서 Spearman을 구하고, 실제 오차를 가장 크게 바꾸는 패치가 예측 기여도 상위 3개에 드는지 본다."""
    from scipy.stats import spearmanr
    c_col, a_col = ("c_d", "dd") if metric == "d" else ("c_l", "dl")
    keys = ["pi", "pj", "pk"]
    left = pt[keys + [c_col]] if len(pt) else pd.DataFrame(columns=keys + [c_col])
    m = left.merge(attr[keys + [a_col]], on=keys, how="outer").fillna(0.0)
    out = dict(n_patches=len(m), spearman=math.nan, top1_in_top3=math.nan)
    if len(m) < 3 or m[a_col].abs().max() == 0:
        return out
    if m[c_col].nunique() > 1 and m[a_col].abs().nunique() > 1:
        out["spearman"] = float(spearmanr(m[c_col], m[a_col].abs())[0])
    best = m.loc[m[a_col].abs().idxmax()]
    top3 = m.sort_values(c_col, ascending=False).head(3)
    out["top1_in_top3"] = float(((top3["pi"] == best["pi"]) & (top3["pj"] == best["pj"]) & (top3["pk"] == best["pk"])).any())
    return out
