"""단계 5: 기하학적 비교 지표. 거리와 길이만 계산하며 안전거리나 위험도로 해석하지 않는다.
Phase 2에서 혈관, 신경섬유, 기능영역을 같은 함수(structure_metrics)에 넣어 확장한다."""
import hashlib, math
import numpy as np
from scipy import ndimage as ndi
from .case import Case, LABELS
from .approach import Path, STEP_MM, sample_mask


def path_points(path: Path, step=STEP_MM):
    L = path.length
    n = max(int(np.ceil(round(L / step, 6))), 1)      # 부동소수점 오차로 샘플 수가 1 달라지는 것을 막는다(JS와 같은 규칙)
    t = np.linspace(0, 1, n + 1)
    return path.entry[None] + t[:, None] * (path.target - path.entry)[None], L / n


def mask_fingerprint(mask):
    """마스크 내용의 짧은 해시. 이름이 같아도 내용이 다르면 다른 캐시 항목이 되게 한다."""
    return hashlib.blake2b(np.packbits(mask).tobytes() + str(mask.shape).encode(), digest_size=8).hexdigest()


class DistanceCache:
    """마스크별 거리 변환(바깥쪽 거리, mm)을 한 번만 계산한다.
    캐시 키는 (이름, 마스크 내용 해시)라서 같은 이름에 다른 마스크가 들어와도 섞이지 않는다.
    같은 케이스의 정답, 예측, 교란 마스크를 한 캐시로 처리할 수 있다."""
    def __init__(self, case: Case):
        self.case, self._d = case, {}

    def outside(self, key, mask):
        k = (key, mask_fingerprint(mask))
        if k not in self._d:
            self._d[k] = ndi.distance_transform_edt(~mask, sampling=self.case.spacing).astype(np.float32)
        return self._d[k]

    def brain_depth(self):
        mask = self.case.brain
        k = ("__brain__", mask_fingerprint(mask))
        if k not in self._d:
            self._d[k] = ndi.distance_transform_edt(mask, sampling=self.case.spacing).astype(np.float32)
        return self._d[k]


def structure_metrics(case, cache, key, mask, pts, ds, source):
    """경로와 한 구조 사이의 최소 거리, 중첩 여부, 구조 내부 통과 길이."""
    if mask.sum() == 0:
        return dict(structure=key, present=False, source=source)
    inside = sample_mask(case, mask, pts) > 0.5
    dist = sample_mask(case, cache.outside(key, mask), pts, order=1)
    return dict(structure=key, present=True, source=source,
                min_distance_mm=round(float(dist.min()), 1),
                intersects=bool(inside.any()),
                traversal_mm=round(float(inside.sum() * ds), 1))


def evaluate_path(case: Case, cache: DistanceCache, path: Path, structures=None, shortest_depth=None):
    """경로 하나의 지표 딕셔너리. structures: {이름: (bool 마스크, 출처)}. 기본은 BraTS 정답 라벨."""
    pts, ds = path_points(path)
    in_brain = sample_mask(case, case.brain, pts) > 0.5
    tumor = case.tumor_all
    in_tumor = sample_mask(case, tumor, pts) > 0.5
    first = np.argmax(in_tumor) if in_tumor.any() else len(pts) - 1
    r = dict(path=path.name, origin=path.origin,
             path_length_mm=round(path.length, 1),
             brain_traversal_mm=round(float(in_brain.sum() * ds), 1),
             healthy_traversal_mm=round(float(first * ds), 1),   # 첫 종양 접촉 전까지 지나는 길이
             target_depth_mm=round(float(sample_mask(case, cache.brain_depth(), path.target[None], order=1)[0]), 1))
    if shortest_depth:
        r["length_vs_shortest"] = round(path.length / shortest_depth, 2)
    if structures is None:
        structures = {f"L{k} {LABELS[k]}": (case.seg == k, "환자 데이터(BraTS 정답 마스크)") for k in LABELS}
    r["structures"] = [structure_metrics(case, cache, k, m, pts, ds, src) for k, (m, src) in structures.items()]
    return r


def path_metrics(case: Case, cache: DistanceCache, path: Path, groups=("TC", "WT", "RC")):
    """연구용 지표(실험 설계 문서 2.2절). 라벨 그룹마다 다음을 돌려준다.
    depth_mm: 첫 접촉 깊이 d_g (진입점에서 처음 닿는 곳까지, 접촉이 없으면 math.inf)
    contact_point_mm: 첫 접촉 위치 (없으면 None)
    traversal_mm: 통과 길이 l_g
    min_distance_mm: 최소 거리 delta_g (겹치면 0)
    contact: 접촉 여부 c_g
    case.seg가 계산 대상 마스크이므로, 예측 마스크는 case.with_seg(pred)로 넘긴다."""
    pts, ds = path_points(path)
    out = {}
    for g in groups:
        mask = case.group_mask(g)
        if mask.sum() == 0:
            out[g] = dict(present=False, contact=False, depth_mm=math.inf, contact_point_mm=None, traversal_mm=0.0, min_distance_mm=math.inf)
            continue
        inside = sample_mask(case, mask, pts) > 0.5
        dist = sample_mask(case, cache.outside(f"group:{g}", mask), pts, order=1)
        hit = bool(inside.any())
        i0 = int(np.argmax(inside)) if hit else None
        out[g] = dict(present=True, contact=hit,
                      depth_mm=float(i0 * ds) if hit else math.inf,
                      contact_point_mm=[float(v) for v in pts[i0]] if hit else None,
                      traversal_mm=float(inside.sum() * ds),
                      min_distance_mm=float(dist.min()))
    return out


def metrics_table(results):
    import pandas as pd
    rows = []
    for r in results:
        row = {k: v for k, v in r.items() if k != "structures"}
        for s in r["structures"]:
            if s.get("present"):
                row[f"{s['structure']} 통과mm"] = s["traversal_mm"]
                row[f"{s['structure']} 최소거리mm"] = s["min_distance_mm"]
        rows.append(row)
    return pd.DataFrame(rows).set_index("path").T
