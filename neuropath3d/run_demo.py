"""데모 케이스별 지표 CSV, 종양 통계 JSON, 스크린샷을 outputs/neuropath/demo/ 에 저장한다.
케이스마다 바로 저장하므로 중간에 끊어도 끝낸 케이스는 남는다."""
import json, sys, traceback
from . import OUT_ROOT
from .case import load_case
from .viewer import Scene
from .metrics import metrics_table

DEMO_CASES = ["BraTS-GLI-02338-100", "BraTS-GLI-02773-100", "BraTS-GLI-02132-100",
              "BraTS-GLI-02169-100", "BraTS-GLI-02307-100"]


def main(cases=None):
    out = OUT_ROOT / "demo"; out.mkdir(parents=True, exist_ok=True)
    for name in cases or DEMO_CASES:
        if (out / f"{name}_metrics.csv").exists():
            print("skip", name); continue
        try:
            sc = Scene(load_case(name), off_screen=True)
            metrics_table(sc.results).to_csv(out / f"{name}_metrics.csv", encoding="utf-8-sig")
            (out / f"{name}_tumor_stats.json").write_text(json.dumps(
                {"target_mm": sc.target.round(1).tolist(), "shortest_straight_depth_mm": round(sc.shortest, 1),
                 "labels": {str(k): v for k, v in sc.stats.items()}}, ensure_ascii=False, indent=1, default=float))
            sc.screenshot(out / f"{name}.png")
            sc.pl.close()
            print("done", name, flush=True)
        except Exception:
            traceback.print_exc()


if __name__ == "__main__":
    main(sys.argv[1:] or None)
