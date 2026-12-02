"""Mode A: 경로를 고정하고 마스크만 바꿔 가며 기하 지표와 오차를 계산한다(실험 설계 문서 5절 Exp 2b).
오차 정의(2.3절): e_m = m(마스크) - m(정답). 두 값이 모두 유한할 때만 연속 오차를 정의하고,
접촉 여부가 다르면 contact_flip(missed: 정답은 접촉, 마스크는 비접촉 / added: 반대)으로 따로 센다."""
import math
import numpy as np
import pandas as pd
from ..case import Case
from ..splits import patient_id
from .geometry import PathSamples, path_metrics_many

GROUPS = ("TC", "WT", "ET", "NETC", "RC")
GT_ID = "GT"


def _diff(a, b):
    return a - b if (math.isfinite(a) and math.isfinite(b)) else math.nan


def mode_a_table(case: Case, paths, masks, groups=GROUPS, patient=None):
    """masks: {마스크 id: 분할 볼륨}. 정답은 id 'GT'로 반드시 포함해야 한다.
    반환: 경로 x 마스크 x 그룹의 긴 형식 DataFrame."""
    if GT_ID not in masks:
        raise ValueError("masks에 정답(GT)이 없어요")
    samples = {p.name: PathSamples(case, p) for p in paths}
    res = {mid: path_metrics_many(case.with_seg(seg), paths, groups, samples) for mid, seg in masks.items()}
    if patient is None:
        try:
            patient = patient_id(case.name)
        except ValueError:                      # BraTS 이름 형식이 아닌 케이스(합성 데이터 등)
            patient = case.name
    pid = patient
    rows = []
    for p in paths:
        for mid in masks:
            for g in groups:
                m, gt = res[mid][p.name][g], res[GT_ID][p.name][g]
                if m["contact"] == gt["contact"]:
                    flip = "none"
                else:
                    flip = "missed" if gt["contact"] else "added"
                rows.append(dict(
                    case=case.name, patient=pid, path=p.name, path_origin=p.origin, path_length_mm=float(p.length),
                    mask=mid, group=g, present=m["present"], contact=m["contact"], depth_mm=m["depth_mm"],
                    traversal_mm=m["traversal_mm"], min_distance_mm=m["min_distance_mm"],
                    gt_present=gt["present"], gt_contact=gt["contact"], gt_depth_mm=gt["depth_mm"],
                    gt_traversal_mm=gt["traversal_mm"], gt_min_distance_mm=gt["min_distance_mm"],
                    e_depth_mm=_diff(m["depth_mm"], gt["depth_mm"]),
                    e_traversal_mm=m["traversal_mm"] - gt["traversal_mm"],
                    e_min_distance_mm=_diff(m["min_distance_mm"], gt["min_distance_mm"]),
                    contact_flip=flip))
    return pd.DataFrame(rows)
