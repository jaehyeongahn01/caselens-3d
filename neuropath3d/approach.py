"""단계 4: 가상 접근 방향. 진입점(뇌 표면)에서 목표점(종양 안)까지의 직선이다.
교육용 비교 대상일 뿐 수술 경로 추천이 아니다."""
from dataclasses import dataclass
import numpy as np
from scipy import ndimage as ndi
from .case import Case

STEP_MM = 0.5


@dataclass
class Path:
    name: str
    entry: np.ndarray      # 세계 좌표 mm
    target: np.ndarray
    origin: str = "preset"  # preset / angles / picked

    @property
    def length(self):
        return float(np.linalg.norm(self.target - self.entry))


def sample_mask(case: Case, mask, pts_world, order=0):
    v = case.world2vox(pts_world).T
    return ndi.map_coordinates(mask.astype(np.float32), v, order=order, mode="constant", cval=0.0)


def unit(v):
    v = np.asarray(v, float)
    return v / np.linalg.norm(v)


def default_target(case: Case, labels=(1, 3)):
    """목표점: 선택한 라벨의 무게중심. 종양 밖이면 가장 가까운 종양 복셀로 옮긴다.
    선택한 라벨이 없으면 전체 종양(라벨>0)을 쓴다."""
    m = case.label_mask(labels)
    if m.sum() == 0:
        m = case.tumor_all
    if m.sum() == 0:
        raise ValueError("종양 마스크가 비어 있습니다")
    c = np.argwhere(m).mean(0)
    if not m[tuple(np.rint(c).astype(int))]:
        _, idx = ndi.distance_transform_edt(~m, return_indices=True)
        c = idx[(slice(None),) + tuple(np.rint(c).astype(int))]
    return case.vox2world(c)[0], m


def strict_target(case: Case, group="TC"):
    """연구용 목표점: 라벨 그룹의 무게중심(그룹 밖이면 가장 가까운 그룹 복셀). 그룹이 비어 있으면 None을 돌려
    '목표점 미정의'를 숨기지 않는다(default_target은 비면 전체 종양으로 대체함)."""
    m = case.group_mask(group)
    if m.sum() == 0:
        return None
    c = np.argwhere(m).mean(0)
    if not m[tuple(np.rint(c).astype(int))]:
        _, idx = ndi.distance_transform_edt(~m, return_indices=True)
        c = idx[(slice(None),) + tuple(np.rint(c).astype(int))]
    return case.vox2world(c)[0]


def entry_from_direction(case: Case, target, direction, max_mm=400):
    """목표점에서 direction(바깥쪽)으로 나아가다 뇌 마스크를 벗어나기 직전 지점을 진입점으로 한다."""
    d = unit(direction)
    ts = np.arange(0, max_mm, STEP_MM)
    pts = target[None] + ts[:, None] * d[None]
    inside = sample_mask(case, case.brain, pts) > 0.5
    out = np.where(~inside)[0]
    if len(out) == 0:
        raise ValueError("뇌 밖으로 나가지 않는 방향입니다")
    i = max(out[0] - 1, 0)
    return pts[i]


def path_from_direction(case, target, direction, name, origin="angles"):
    return Path(name, entry_from_direction(case, target, direction), np.asarray(target, float), origin)


def direction_from_angles(azimuth_deg, elevation_deg):
    """세계 좌표(RAS): 방위각 0 = +X(오른쪽), 90 = +Y(앞쪽). 고각 90 = +Z(위)."""
    a, e = np.radians(azimuth_deg), np.radians(elevation_deg)
    return np.array([np.cos(e) * np.cos(a), np.cos(e) * np.sin(a), np.sin(e)])


def preset_candidates(case: Case, target):
    """중립적 기본 후보 3개. 위쪽, 가까운 옆쪽, 가까운 앞/뒤쪽. 최적 경로 추천이 아니다."""
    center = case.vox2world(np.argwhere(case.brain).mean(0))[0]
    sx = 1.0 if target[0] >= center[0] else -1.0   # 종양이 있는 쪽 바깥
    sy = 1.0 if target[1] >= center[1] else -1.0
    dirs = {"A": ([0, 0, 1], "위(Superior)"), "B": ([sx, 0, 0], "옆(Lateral)"),
            "C": ([0, sy, 0], "앞/뒤(Anterior/Posterior)")}
    out = []
    for k, (d, desc) in dirs.items():
        p = path_from_direction(case, target, d, k, origin="preset")
        p.desc = desc
        out.append(p)
    return out


def fibonacci_dirs(n=400):
    i = np.arange(n) + 0.5
    phi = np.arccos(1 - 2 * i / n)
    th = np.pi * (1 + 5 ** 0.5) * i
    return np.c_[np.cos(th) * np.sin(phi), np.sin(th) * np.sin(phi), np.cos(phi)]


def shortest_straight_depth(case, target, n=400):
    """샘플한 방향 중 뇌 표면까지 직선거리가 가장 짧은 값(mm). 비교의 기준으로만 쓴다."""
    best = np.inf
    for d in fibonacci_dirs(n):
        try:
            e = entry_from_direction(case, target, d)
        except ValueError:
            continue
        best = min(best, float(np.linalg.norm(e - target)))
    return best


def snap_to_surface(case, picked_world, target):
    """3D 화면에서 찍은 점을 목표점 기준 방향으로 바꿔 뇌 표면 진입점으로 맞춘다."""
    d = np.asarray(picked_world, float) - np.asarray(target, float)
    return entry_from_direction(case, target, d)
