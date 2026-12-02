"""전체 BraTS 케이스의 seg를 훑어 케이스 목록 CSV를 만든다. 중단 후 재실행하면 이어서 한다."""
import csv, sys
import numpy as np, nibabel as nib
from . import BRATS_ROOT, OUT_ROOT

FIELDS = ["case", "patient", "timepoint", "shape", "spacing", "axcodes",
          "n_nonzero_seg", "vox_label1", "vox_label2", "vox_label3", "vox_label4",
          "other_labels", "bbox_center_x", "bbox_center_y", "bbox_center_z"]

def main():
    OUT_ROOT.mkdir(parents=True, exist_ok=True)
    path = OUT_ROOT / "case_list.csv"
    done = set()
    if path.exists():
        with open(path, newline="") as f:
            done = {r["case"] for r in csv.DictReader(f)}
    cases = sorted(p.name for p in BRATS_ROOT.iterdir() if p.is_dir())
    new = not path.exists()
    with open(path, "a", newline="") as f:
        w = csv.DictWriter(f, FIELDS)
        if new: w.writeheader()
        for i, c in enumerate(cases):
            if c in done: continue
            im = nib.load(BRATS_ROOT / c / f"{c}-seg.nii.gz")
            seg = np.rint(np.asarray(im.dataobj)).astype(np.int16)
            vals, cnt = np.unique(seg, return_counts=True)
            d = dict(zip(vals.tolist(), cnt.tolist()))
            nz = np.argwhere(seg > 0)
            ctr = (im.affine @ np.append(nz.mean(0), 1))[:3] if len(nz) else [np.nan]*3
            _, pat, tp = c.rsplit("-", 2)[0], c.split("-")[2], c.split("-")[3]
            w.writerow(dict(case=c, patient=pat, timepoint=tp, shape=im.shape,
                spacing=tuple(round(float(z), 3) for z in im.header.get_zooms()),
                axcodes="".join(nib.aff2axcodes(im.affine)),
                n_nonzero_seg=int((seg > 0).sum()),
                vox_label1=d.get(1, 0), vox_label2=d.get(2, 0), vox_label3=d.get(3, 0), vox_label4=d.get(4, 0),
                other_labels=[k for k in d if k not in (0, 1, 2, 3, 4)],
                bbox_center_x=round(float(ctr[0]), 1), bbox_center_y=round(float(ctr[1]), 1), bbox_center_z=round(float(ctr[2]), 1)))
            f.flush()
            if i % 100 == 0: print(i, c, file=sys.stderr, flush=True)

if __name__ == "__main__":
    main()
