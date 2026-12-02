"""모델이 없을 때 파이프라인을 개발하고 검증하려고 만드는 '가상 앙상블'.
정답을 교란해서 만든 멤버들이라 실제 모델의 불확실성과 오차의 관계를 대표하지 않는다.
이 코드가 만든 결과는 코드 점검용이고 연구 결과로 보고하지 않는다.

구조: 공통 편향(모든 멤버가 같이 틀리는 오차, 앙상블 분산에 안 보임) + 멤버별 무작위 오차."""
import numpy as np
from scipy import ndimage as ndi
from ..case import Case
from .perturb import perturb_seg, GROUP_DEFS


def synthetic_ensemble(case: Case, K=5, bias_mm=1.0, member_mm=0.7, corr_mm=4.0, seed=0, prob_sigma_vox=0.8):
    """반환: dict(members=[seg,...], bias_seg=seg, P={그룹: float32 확률}, pred_seg=int8)."""
    bias = perturb_seg(case.seg, case.spacing, "jitter", bias_mm, seed=seed, corr_mm=corr_mm) if bias_mm > 0 else case.seg.copy()
    members = [perturb_seg(bias, case.spacing, "jitter", member_mm, seed=seed + 1 + k, corr_mm=corr_mm) for k in range(K)]
    P = {}
    for g, labs in GROUP_DEFS:
        ind = np.mean([np.isin(m, labs) for m in members], axis=0).astype(np.float32)
        P[g] = ndi.gaussian_filter(ind, prob_sigma_vox) if prob_sigma_vox else ind
    return dict(members=members, bias_seg=bias, P=P, pred_seg=seg_from_group_probs(P))


def seg_from_group_probs(P):
    """그룹 확률(WT, TC, ET, RC)을 0.5에서 이진화하고 포함 관계(ET ⊂ TC ⊂ WT)를 강제해 라벨 분할로 되돌린다."""
    et = P["ET"] > 0.5
    tc = (P["TC"] > 0.5) | et
    wt = (P["WT"] > 0.5) | tc
    out = np.zeros(wt.shape, np.int8)
    out[wt] = 2
    out[tc] = 1
    out[et] = 3
    out[(P["RC"] > 0.5) & ~wt] = 4
    return out
