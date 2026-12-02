"""웹 뷰어(JS)와 Python 엔진의 경로 지표 일치 검사.
같은 케이스, 같은 방향(기본 A/B/C와 각도 경로 몇 개)에서 두 구현의 값을 비교하고 CSV로 저장한다.
필요: node, puppeteer-core(NODE_PATH로 지정), Chrome, neuropath_web/data/<케이스>.js
사용: NODE_PATH=/tmp/pp/node_modules python scripts/js_parity.py [케이스...]"""
import json, os, subprocess, sys
from pathlib import Path
import numpy as np, pandas as pd
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from neuropath3d import OUT_ROOT
from neuropath3d.case import load_case, LABELS
from neuropath3d.approach import default_target, Path as P, entry_from_direction, shortest_straight_depth
from neuropath3d.metrics import DistanceCache, evaluate_path

ANGLES = [[0, 0], [90, 0], [180, 30], [-45, 45], [30, 80]]
TOL_LEN = 0.11      # Python은 0.1 mm로 반올림해서 돌려줌
TOL_MIN = 1.2       # JS의 최소거리는 경계 복셀 근사(약 ±1 mm)


def run_js(cases):
    cmd = ["node", str(ROOT / "scripts" / "js_parity_runner.js"), str(ROOT / "neuropath_web" / "index.html"),
           json.dumps(cases), json.dumps(ANGLES)]
    r = subprocess.run(cmd, capture_output=True, text=True, env=os.environ)
    if r.returncode != 0:
        raise SystemExit("JS 실행 실패: " + r.stderr[-500:])
    return json.loads(r.stdout.strip().splitlines()[-1])


def main():
    cases = sys.argv[1:] or sorted(p.stem for p in (ROOT / "neuropath_web" / "data").glob("BraTS-*.js"))
    res = run_js(cases)
    if res["errors"]:
        print("페이지 오류:", res["errors"])
    rows = []
    for name in cases:
        c = load_case(name)
        tg, _ = default_target(c)
        js = res["out"][name]
        cache = DistanceCache(c)
        sd = shortest_straight_depth(c, tg)
        rows.append(dict(case=name, path="target", field="target_mm", js=None, py=None, abs_diff=float(np.abs(np.array(js["target"]) - tg).max()), tol=0.01))
        for jp in js["paths"]:
            d = np.array(jp["dir"], float)
            e = entry_from_direction(c, tg, d)
            r = evaluate_path(c, cache, P(jp["name"], e, tg), shortest_depth=sd)
            rows.append(dict(case=name, path=jp["name"], field="entry_mm", js=None, py=None, abs_diff=float(np.abs(np.array(jp["entry"]) - e).max()), tol=0.01))
            for k_js, k_py in (("length", "path_length_mm"), ("brain", "brain_traversal_mm"), ("healthy", "healthy_traversal_mm")):
                rows.append(dict(case=name, path=jp["name"], field=k_py, js=jp[k_js], py=r[k_py], abs_diff=abs(jp[k_js] - r[k_py]), tol=TOL_LEN))
            rows.append(dict(case=name, path=jp["name"], field="length_vs_shortest", js=jp["ratio"], py=r["length_vs_shortest"],
                             abs_diff=abs(jp["ratio"] - r["length_vs_shortest"]), tol=0.02))
            for s in r["structures"]:
                if not s.get("present"):
                    continue
                k = s["structure"].split()[0][1:]
                lab = jp["labels"].get(k)
                if lab is None:
                    rows.append(dict(case=name, path=jp["name"], field=f"L{k}", js=None, py=None, abs_diff=np.inf, tol=0))
                    continue
                rows.append(dict(case=name, path=jp["name"], field=f"L{k}_traversal_mm", js=lab["trav"], py=s["traversal_mm"], abs_diff=abs(lab["trav"] - s["traversal_mm"]), tol=TOL_LEN))
                rows.append(dict(case=name, path=jp["name"], field=f"L{k}_intersects", js=bool(lab["hit"]), py=bool(s["intersects"]), abs_diff=float(bool(lab["hit"]) != bool(s["intersects"])), tol=0))
                if not s["intersects"]:
                    rows.append(dict(case=name, path=jp["name"], field=f"L{k}_min_distance_mm", js=lab["min"], py=s["min_distance_mm"], abs_diff=abs(lab["min"] - s["min_distance_mm"]), tol=TOL_MIN))
        print("완료:", name, flush=True)
    t = pd.DataFrame(rows)
    t["ok"] = t["abs_diff"] <= t["tol"]
    out = OUT_ROOT / "phase1_5" / "js_python_parity.csv"
    t.to_csv(out, index=False, encoding="utf-8-sig")
    print(f"비교 {len(t)}건, 허용 오차 밖 {int((~t.ok).sum())}건 -> {out}")
    if (~t.ok).any():
        print(t[~t.ok].to_string(index=False))


if __name__ == "__main__":
    main()
