"""변경 전후 스냅샷 비교. 같은 케이스, 같은 경로에서 값이 달라진 항목을 표로 출력하고 저장한다."""
import json, sys
from pathlib import Path
import pandas as pd
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from neuropath3d import OUT_ROOT

d = OUT_ROOT / "phase1_5"
b = json.loads((d / "snapshot_before.json").read_text())["cases"]
a = json.loads((d / "snapshot_after.json").read_text())["cases"]
rows = []
for name in b:
    rb, ra = b[name], a[name]
    row = dict(case=name, brain_vox_before=rb["brain_voxels"], brain_vox_after=ra["brain_voxels"],
               seg_outside_image_mask=rb["seg_outside_image_mask"], target_same=rb["target"] == ra["target"],
               shortest_before=rb["shortest_depth"], shortest_after=ra["shortest_depth"])
    diffs = []
    for p in rb["paths"]:
        pb, pa = rb["paths"][p], ra["paths"][p]
        for k in ("entry", "length", "brain", "healthy", "ratio", "structures"):
            if pb[k] != pa[k]:
                diffs.append(f"{p}.{k}")
    row["changed_fields"] = ", ".join(diffs) or "-"
    rows.append(row)
t = pd.DataFrame(rows)
print(t.to_string(index=False))
t.to_csv(d / "before_after_comparison.csv", index=False, encoding="utf-8-sig")
print("\n케이스 수:", len(t), "| 값이 바뀐 케이스:", int((t.changed_fields != '-').sum()))
