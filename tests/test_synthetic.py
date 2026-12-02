"""단계 7: 합성 데이터(구 모양 뇌, 구 모양 종양)로 거리·길이 계산을 해석적 값과 비교한다."""
import numpy as np
from neuropath3d.case import Case
from neuropath3d.approach import Path, entry_from_direction, default_target
from neuropath3d.metrics import DistanceCache, evaluate_path
from neuropath3d.mesh import tumor_stats


def make_case(spacing=1.0):
    n = 101
    aff = np.diag([spacing, spacing, spacing, 1.0]); aff[:3, 3] = -50 * spacing  # 중심이 원점
    g = np.indices((n, n, n)).astype(float) - 50
    r = np.sqrt((g ** 2).sum(0)) * spacing
    brain = r <= 40
    seg = np.zeros((n, n, n), np.int8)
    tc = np.sqrt(((g - np.array([20, 0, 0])[:, None, None, None]) ** 2).sum(0)) * spacing
    seg[tc <= 8] = 3                      # 중심 (20,0,0) 반지름 8 mm
    return Case("synthetic", aff, np.array([spacing] * 3), {}, seg, brain)


def test_entry_and_length():
    c = make_case()
    tg = np.array([20.0, 0, 0])
    e = entry_from_direction(c, tg, [1, 0, 0])
    assert abs(e[0] - 40) <= 1.0                       # 뇌 표면 반지름 40 mm
    m = evaluate_path(c, DistanceCache(c), Path("t", e, tg))
    assert abs(m["path_length_mm"] - 20) <= 1.0
    # 종양 반지름 8 mm: 진입 후 12 mm 지점에서 종양 접촉 -> 접촉 전 길이는 약 12 mm
    assert abs(m["healthy_traversal_mm"] - 12) <= 1.5
    et = [s for s in m["structures"] if s["structure"].startswith("L3")][0]
    assert et["intersects"] and abs(et["traversal_mm"] - 8) <= 1.5   # 접촉부터 목표점(중심)까지 약 8 mm


def test_distance_to_structure_not_touching():
    c = make_case()
    cache = DistanceCache(c)
    # 종양에서 떨어진 y 방향 경로: 목표점을 (0,20,0)으로 두고 종양까지 거리 확인
    p = Path("y", np.array([0.0, 40, 0]), np.array([0.0, 20, 0]))
    m = evaluate_path(c, cache, p)
    et = [s for s in m["structures"] if s["structure"].startswith("L3")][0]
    # 경로 끝(0,20,0)과 종양 중심(20,0,0) 거리 28.28 -> 표면까지 약 20.28 mm
    assert not et["intersects"] and abs(et["min_distance_mm"] - 20.28) <= 1.5


def test_volume_and_anisotropic_spacing():
    c = make_case(spacing=1.0)
    st = tumor_stats(c, c.seg == 3)
    assert abs(st["volume_ml"] - 4 / 3 * np.pi * 8 ** 3 / 1000) < 0.1
    c2 = make_case(spacing=2.0)   # 복셀 간격 2 mm: 같은 구(반지름 8 mm)의 부피는 mm 단위로 같아야 한다
    st2 = tumor_stats(c2, c2.seg == 3)
    assert abs(st2["volume_ml"] - 4 / 3 * np.pi * 8 ** 3 / 1000) < 0.15


def test_default_target_in_tumor():
    c = make_case()
    tg, _ = default_target(c, labels=(3,))
    assert np.linalg.norm(tg - np.array([20, 0, 0])) < 1.5
