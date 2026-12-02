"""경로 집합 생성(실험 설계 문서 1.4절). 정답 마스크로 목표점을 정하고 기본 A/B/C와 균등 샘플한 방향을 더한다.
규칙은 잠정안이고, 사용한 규칙은 경로 파일의 extra에 기록한다."""
import numpy as np
from ..approach import (Path, strict_target, preset_candidates, fibonacci_dirs, entry_from_direction)
from ..case import Case


def _farthest_point_sampling(dirs, n, start):
    chosen = [start]
    d = np.arccos(np.clip(dirs @ dirs[start], -1, 1))
    while len(chosen) < min(n, len(dirs)):
        nxt = int(np.argmax(d))
        chosen.append(nxt)
        d = np.minimum(d, np.arccos(np.clip(dirs @ dirs[nxt], -1, 1)))
    return chosen


def make_pathset(case: Case, group="TC", n_select=16, n_candidates=400, max_ratio=2.0, include_presets=True):
    """반환: (경로 목록, 규칙 정보). 목표점이 정의되지 않으면 (None, 정보)."""
    target = strict_target(case, group)
    rule = dict(target_group=group, n_select=n_select, n_candidates=n_candidates, max_ratio=max_ratio, include_presets=include_presets)
    if target is None:
        return None, dict(rule, status="target_undefined")
    dirs, entries, lengths = [], [], []
    for d in fibonacci_dirs(n_candidates):
        try:
            e = entry_from_direction(case, target, d)
        except ValueError:
            continue
        dirs.append(d); entries.append(e); lengths.append(float(np.linalg.norm(e - target)))
    dirs, lengths = np.array(dirs), np.array(lengths)
    shortest = float(lengths.min())
    keep = np.where(lengths <= max_ratio * shortest)[0]          # 너무 긴 경로(뇌를 가로지르는 방향)는 제외
    kd = dirs[keep]
    sel = _farthest_point_sampling(kd, n_select, int(np.argmin(lengths[keep])))
    paths = []
    if include_presets:
        paths += preset_candidates(case, target)
    for i, j in enumerate(sel):
        k = keep[j]
        paths.append(Path(f"F{i:02d}", np.asarray(entries[k], float), np.asarray(target, float), "fibonacci"))
    return paths, dict(rule, status="ok", shortest_straight_depth_mm=shortest, n_kept=int(len(keep)), target_mm=[float(x) for x in target])
