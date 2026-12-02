"""경로와 마스크 사이의 기하 지표(실험 설계 문서 2.2절)를 빠르게 계산한다.
metrics.path_metrics(거리 변환 기반)와 같은 정의이고, 최소 거리만 KD-tree로 구해서 마스크 수가 많아도 빠르다."""
import math
import numpy as np
from scipy import ndimage as ndi
from scipy.spatial import cKDTree
from ..approach import Path, STEP_MM
from ..case import Case
from ..metrics import path_points


class PathSamples:
    """경로를 따라 0.5 mm 간격 샘플과 각 샘플이 속한 가장 가까운 복셀."""
    def __init__(self, case: Case, path: Path, step=STEP_MM):
        self.path = path
        self.pts, self.ds = path_points(path, step)
        self.shape = case.seg.shape
        v = np.floor(case.world2vox(self.pts) + 0.5).astype(int)
        self.vid = v
        self.ok = ((v >= 0) & (v < np.array(self.shape))).all(1)
        self.lin = np.ravel_multi_index(np.clip(v, 0, np.array(self.shape) - 1).T, self.shape)

    def inside(self, mask):
        out = np.zeros(len(self.pts), bool)
        out[self.ok] = mask.take(self.lin[self.ok])
        return out


class MaskIndex:
    """한 마스크의 경계 복셀 KD-tree (필요할 때만 만든다)."""
    def __init__(self, case: Case, mask):
        self.case, self.mask = case, mask
        self.count = int(mask.sum())
        self._tree = None

    @property
    def tree(self):
        if self._tree is None and self.count:
            nz = np.argwhere(self.mask)
            lo = np.maximum(nz.min(0) - 1, 0)
            hi = np.minimum(nz.max(0) + 2, self.mask.shape)
            sl = tuple(slice(a, b) for a, b in zip(lo, hi))
            sub = self.mask[sl]
            bnd = sub & ~ndi.binary_erosion(sub, border_value=0)
            ijk = np.argwhere(bnd) + lo
            self._tree = cKDTree(self.case.vox2world(ijk))
        return self._tree

    def min_distance(self, pts):
        return math.inf if self.count == 0 else float(self.tree.query(pts)[0].min())


def metrics_for(idx: MaskIndex, ps: PathSamples):
    """d, 접촉 위치, l, delta, 접촉 여부 (metrics.path_metrics와 같은 키)."""
    if idx.count == 0:
        return dict(present=False, contact=False, depth_mm=math.inf, contact_point_mm=None, traversal_mm=0.0, min_distance_mm=math.inf)
    inside = ps.inside(idx.mask)
    hit = bool(inside.any())
    i0 = int(np.argmax(inside)) if hit else None
    return dict(present=True, contact=hit,
                depth_mm=float(i0 * ps.ds) if hit else math.inf,
                contact_point_mm=[float(v) for v in ps.pts[i0]] if hit else None,
                traversal_mm=float(inside.sum() * ps.ds),
                min_distance_mm=0.0 if hit else idx.min_distance(ps.pts))


def path_metrics_many(case: Case, paths, groups, samples=None):
    """case.seg 기준으로 모든 경로 x 라벨 그룹의 지표. 반환: {경로 이름: {그룹: 지표}}.
    samples: {경로 이름: PathSamples}를 넘기면 재사용한다."""
    idxs = {g: MaskIndex(case, case.group_mask(g)) for g in groups}
    out = {}
    for p in paths:
        ps = samples[p.name] if samples is not None else PathSamples(case, p)
        out[p.name] = {g: metrics_for(idxs[g], ps) for g in groups}
    return out
