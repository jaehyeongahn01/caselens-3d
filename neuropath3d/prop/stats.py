"""환자 단위 군집 부트스트랩과 평가 지표(실험 설계 문서 4절).
같은 환자의 케이스와 경로는 서로 독립이 아니므로, 신뢰구간은 환자를 복원 추출해서 구한다."""
import numpy as np
import pandas as pd
from scipy.stats import rankdata, spearmanr


def cluster_index(df, cluster_col="patient"):
    """{클러스터: 행 번호 배열}"""
    return {k: np.asarray(v) for k, v in df.reset_index(drop=True).groupby(cluster_col).indices.items()}


def cluster_bootstrap(groups, fn, B=2000, seed=0, alpha=0.05):
    """groups: {클러스터: 행 번호 배열}, fn(행 번호 배열) -> 숫자.
    반환: (전체 추정값, 하한, 상한, 유효 부트스트랩 수). NaN 결과는 제외한다."""
    keys = list(groups)
    all_idx = np.concatenate([groups[k] for k in keys])
    point = fn(all_idx)
    rng = np.random.RandomState(seed)
    vals = []
    for _ in range(B):
        pick = rng.randint(0, len(keys), len(keys))
        idx = np.concatenate([groups[keys[i]] for i in pick])
        v = fn(idx)
        if v is not None and np.isfinite(v):
            vals.append(v)
    if not vals:
        return point, np.nan, np.nan, 0
    lo, hi = np.percentile(vals, [100 * alpha / 2, 100 * (1 - alpha / 2)])
    return point, float(lo), float(hi), len(vals)


def quantile_ci(df, col, q=0.5, cluster_col="patient", B=2000, seed=0):
    """열의 분위수(예: 중앙값, 90번째 백분위)와 환자 군집 부트스트랩 CI. NaN 행은 제외."""
    d = df[[col, cluster_col]].dropna().reset_index(drop=True)
    if d.empty:
        return np.nan, np.nan, np.nan, 0
    v = d[col].to_numpy(float)
    return cluster_bootstrap(cluster_index(d, cluster_col), lambda idx: float(np.quantile(v[idx], q)), B, seed)


def auroc(score, label):
    """Mann-Whitney 방식 AUROC. label은 0/1. 한쪽 클래스가 없으면 NaN."""
    score, label = np.asarray(score, float), np.asarray(label, bool)
    n1, n0 = label.sum(), (~label).sum()
    if n1 == 0 or n0 == 0:
        return np.nan
    r = rankdata(score)
    return float((r[label].sum() - n1 * (n1 + 1) / 2) / (n1 * n0))


def spearman(x, y):
    x, y = np.asarray(x, float), np.asarray(y, float)
    if len(x) < 3 or np.ptp(x) == 0 or np.ptp(y) == 0:
        return np.nan
    return float(spearmanr(x, y)[0])


def spearman_ci(df, x, y, cluster_col="patient", B=2000, seed=0):
    d = df[[x, y, cluster_col]].dropna().reset_index(drop=True)
    xv, yv = d[x].to_numpy(float), d[y].to_numpy(float)
    return cluster_bootstrap(cluster_index(d, cluster_col), lambda idx: spearman(xv[idx], yv[idx]), B, seed)


def auroc_ci(df, score, label, cluster_col="patient", B=2000, seed=0):
    d = df[[score, label, cluster_col]].dropna().reset_index(drop=True)
    s, l = d[score].to_numpy(float), d[label].to_numpy(bool)
    return cluster_bootstrap(cluster_index(d, cluster_col), lambda idx: auroc(s[idx], l[idx]), B, seed)


def delta_auroc_ci(df, score_a, score_b, label, cluster_col="patient", B=2000, seed=0):
    """AUROC(a) - AUROC(b)의 쌍체 군집 부트스트랩(같은 재표집 환자에서 두 값을 모두 계산)."""
    d = df[[score_a, score_b, label, cluster_col]].dropna().reset_index(drop=True)
    a, b, l = d[score_a].to_numpy(float), d[score_b].to_numpy(float), d[label].to_numpy(bool)
    return cluster_bootstrap(cluster_index(d, cluster_col), lambda idx: auroc(a[idx], l[idx]) - auroc(b[idx], l[idx]), B, seed)
