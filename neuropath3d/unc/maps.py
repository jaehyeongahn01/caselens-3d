"""복셀 불확실성 지도(실험 설계 문서 3.1절). 입력은 클래스 그룹 확률 P in [0,1]."""
import numpy as np

EPS = 1e-6


def binary_entropy(P):
    """정규화한 이진 엔트로피 H in [0,1] (log2 기준)."""
    p = np.clip(np.asarray(P, np.float32), EPS, 1 - EPS)
    return (-(p * np.log2(p) + (1 - p) * np.log2(1 - p))).astype(np.float32)


def error_probability(P):
    """q = min(P, 1-P): 평균 확률로 만든 마스크(P>0.5)의 이 복셀 라벨이 틀렸을 확률의 모델 추정."""
    P = np.asarray(P, np.float32)
    return np.minimum(P, 1 - P)


def ensemble_mean(member_probs):
    return np.mean(np.stack(member_probs), axis=0, dtype=np.float32)


def ensemble_variance(member_probs):
    return np.var(np.stack(member_probs), axis=0).astype(np.float32)


def mutual_information(member_probs):
    """MI = H(mean P) - mean H(P_k): 멤버 간 불일치(인식론적 불확실성)."""
    mean_p = ensemble_mean(member_probs)
    return np.maximum(binary_entropy(mean_p) - np.mean([binary_entropy(p) for p in member_probs], axis=0), 0).astype(np.float32)
