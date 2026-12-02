"""Phase 1.5 변경 전후 비교용 스냅샷. 같은 케이스에서 뇌 마스크, 목표점, 경로 A/B/C 지표를 JSON으로 저장한다.
사용: python scripts/phase15_snapshot.py <라벨(before/after)>"""
import json, sys
from pathlib import Path
import numpy as np, pandas as pd
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from neuropath3d import OUT_ROOT
from neuropath3d.case import load_case, make_brain_mask, MODALITIES
from neuropath3d.approach import default_target, preset_candidates, shortest_straight_depth
from neuropath3d.metrics import DistanceCache, evaluate_path
import nibabel as nib
from neuropath3d import BRATS_ROOT

label = sys.argv[1]
cl = pd.read_csv(OUT_ROOT / "case_list.csv")
demo = ["BraTS-GLI-02338-100", "BraTS-GLI-02773-100", "BraTS-GLI-02132-100", "BraTS-GLI-02169-100", "BraTS-GLI-02307-100"]
rc = cl[(cl.vox_label4 > 0) & (cl.vox_label3 > 0)].case.iloc[::97].tolist()[:8]       # 절제강 있는 케이스 일부
cases = demo + rc
out = {"label": label, "cases": {}}
for name in cases:
    c = load_case(name)
    raw = {m: np.asarray(nib.load(BRATS_ROOT / name / f"{name}-{m}.nii.gz").dataobj, dtype=np.float32) for m in MODALITIES}
    img_mask = make_brain_mask(raw)
    rec = dict(brain_voxels=int(c.brain.sum()), image_mask_voxels=int(img_mask.sum()),
               seg_outside_image_mask=int(((c.seg > 0) & ~img_mask).sum()), seg_voxels=int((c.seg > 0).sum()))
    tg, _ = default_target(c)
    cache = DistanceCache(c); sd = shortest_straight_depth(c, tg)
    rec["target"] = [round(float(x), 2) for x in tg]; rec["shortest_depth"] = round(float(sd), 2)
    rec["paths"] = {}
    for p in preset_candidates(c, tg):
        r = evaluate_path(c, cache, p, shortest_depth=sd)
        rec["paths"][p.name] = dict(entry=[round(float(x), 2) for x in p.entry], length=r["path_length_mm"], brain=r["brain_traversal_mm"],
                                    healthy=r["healthy_traversal_mm"], ratio=r.get("length_vs_shortest"),
                                    structures={s["structure"].split()[0]: [s.get("traversal_mm"), s.get("min_distance_mm")] for s in r["structures"] if s.get("present")})
    out["cases"][name] = rec
    print(name, rec["seg_outside_image_mask"], flush=True)
(OUT_ROOT / "phase1_5" / f"snapshot_{label}.json").write_text(json.dumps(out, ensure_ascii=False, indent=1))
