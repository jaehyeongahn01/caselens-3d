"""전체 케이스에서 '정답 분할이 영상 기반 뇌 마스크 밖에 있는 복셀 수'를 센다(뇌 마스크 변경의 영향 범위 확인).
이어서 실행 가능: 이미 기록된 케이스는 건너뛴다."""
import csv, sys
from pathlib import Path
import numpy as np, nibabel as nib
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from neuropath3d import OUT_ROOT, BRATS_ROOT
from neuropath3d.case import make_brain_mask, MODALITIES

out = OUT_ROOT / "phase1_5" / "seg_outside_image_mask.csv"
done = set()
if out.exists():
    done = {r["case"] for r in csv.DictReader(open(out))}
cases = sorted(p.name for p in BRATS_ROOT.iterdir() if p.is_dir())
new = not out.exists()
with open(out, "a", newline="") as f:
    w = csv.DictWriter(f, ["case", "seg_voxels", "seg_outside_image_mask"])
    if new:
        w.writeheader()
    for i, name in enumerate(cases):
        if name in done:
            continue
        raw = {m: np.asarray(nib.load(BRATS_ROOT / name / f"{name}-{m}.nii.gz").dataobj, dtype=np.float32) for m in MODALITIES}
        seg = np.rint(np.asarray(nib.load(BRATS_ROOT / name / f"{name}-seg.nii.gz").dataobj)) > 0
        m = make_brain_mask(raw)
        w.writerow(dict(case=name, seg_voxels=int(seg.sum()), seg_outside_image_mask=int((seg & ~m).sum())))
        f.flush()
        if i % 100 == 0:
            print(i, name, flush=True)
