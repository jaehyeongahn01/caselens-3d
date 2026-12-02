"""Exp 2a: 정답 노이즈 하한. 정답 마스크를 작게 교란했을 때 같은 경로의 기하 지표가 얼마나 변하는지 측정한다.
모델이 필요 없다. 시험 집합은 열지 않는다(기본 보정 집합).

사용:
  python -m neuropath3d.prop.noise_floor run [--splits calib] [--max-cases N] [--out DIR]
  python -m neuropath3d.prop.noise_floor summarize [--out DIR]
케이스마다 결과를 바로 저장하고, 다시 실행하면 이어서 한다."""
import argparse, json, sys, time, traceback
from pathlib import Path
import numpy as np
import pandas as pd
from .. import OUT_ROOT
from ..case import load_case
from ..paths_io import save_paths
from ..splits import load_splits, cases_in
from . import stats
from .modeA import mode_a_table, GROUPS, GT_ID
from .pathset import make_pathset
from .perturb import perturb_seg, standard_perturbations

DEFAULT_DIR = OUT_ROOT / "phase4_dev" / "exp2a_noise_floor"
METRICS = {"depth": "e_depth_mm", "traversal": "e_traversal_mm", "min_distance": "e_min_distance_mm"}


def run(out_dir=DEFAULT_DIR, splits=("calib",), max_cases=None, allow_test=False, groups=GROUPS, n_select=16):
    out_dir = Path(out_dir)
    if "test" in splits and not allow_test:
        raise SystemExit("시험 집합은 열지 않아요(--allow-test로만 허용). Exp 2a는 모델이 필요 없으므로 보정/학습 집합으로 충분해요.")
    sp = load_splits()
    names = cases_in(sp, splits)
    if max_cases:
        names = names[:max_cases]
    (out_dir / "paths").mkdir(parents=True, exist_ok=True)
    long_f, log_f = out_dir / "exp2a_long.csv", out_dir / "cases_log.csv"
    done = set(pd.read_csv(log_f)["case"]) if log_f.exists() else set()
    perts = standard_perturbations()
    meta = dict(splits=list(splits), perturbations=[p[0] for p in perts], groups=list(groups), n_select=n_select,
                note="정답 마스크 교란. 실제 평가자 간 차이나 모델 오차를 대표하지 않음")
    (out_dir / "run_meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1))
    for i, name in enumerate(names):
        if name in done:
            continue
        t0 = time.time()
        status, n_rows = "ok", 0
        try:
            case = load_case(name)
            paths, info = make_pathset(case, "TC", n_select=n_select)
            if paths is None:
                status = info["status"]
            else:
                save_paths(out_dir / "paths" / f"{name}.json", name, paths, paths[0].target, mode="A", reference="GT",
                           target_group="TC", brain_mask_version=case.brain_version, extra=info)
                masks = {GT_ID: case.seg}
                for pid, kind, amt, seed in perts:
                    masks[pid] = perturb_seg(case.seg, case.spacing, kind, amt, seed=seed)
                t = mode_a_table(case, paths, masks, groups=groups)
                t = t[t["mask"] != GT_ID]
                t.to_csv(long_f, mode="a", header=not long_f.exists(), index=False)
                n_rows = len(t)
        except Exception:
            status = "error: " + traceback.format_exc().strip().splitlines()[-1]
        pd.DataFrame([dict(case=name, status=status, rows=n_rows, seconds=round(time.time() - t0, 1))]).to_csv(
            log_f, mode="a", header=not log_f.exists(), index=False)
        print(f"[{i + 1}/{len(names)}] {name} {status} {time.time() - t0:.1f}s", flush=True)


def summarize(out_dir=DEFAULT_DIR, B=500):
    out_dir = Path(out_dir)
    df = pd.read_csv(out_dir / "exp2a_long.csv")
    rows = []
    for (mask, g), d in df.groupby(["mask", "group"]):
        d = d[d["gt_present"]]
        if d.empty:
            continue
        base = dict(mask=mask, group=g, n_paths=len(d), n_patients=d["patient"].nunique(),
                    contact_missed=float((d["contact_flip"] == "missed").mean()), contact_added=float((d["contact_flip"] == "added").mean()))
        for mname, col in METRICS.items():
            a = d.assign(abs_err=d[col].abs())
            row = dict(base, metric=mname, n_defined=int(a["abs_err"].notna().sum()))
            for q, nm in ((0.5, "median"), (0.9, "p90")):
                est, lo, hi, _ = stats.quantile_ci(a, "abs_err", q, B=B)
                row.update({f"{nm}_abs_mm": est, f"{nm}_lo": lo, f"{nm}_hi": hi})
            rows.append(row)
    s = pd.DataFrame(rows)
    s.to_csv(out_dir / "exp2a_summary.csv", index=False, encoding="utf-8-sig")
    try:
        _figure(df, out_dir)
    except Exception as e:                      # 그림 실패가 요약을 막지 않도록
        print("그림 생성 실패:", e)
    return s


def _figure(df, out_dir):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    plt.rcParams["font.family"] = "AppleGothic"
    plt.rcParams["axes.unicode_minus"] = False
    order = [p[0] for p in standard_perturbations()]
    fig, axes = plt.subplots(1, 2, figsize=(13, 4.5))
    for ax, (col, title) in zip(axes, (("e_depth_mm", "|첫 접촉 깊이 오차| (TC)"), ("e_traversal_mm", "|통과 길이 오차| (TC)"))):
        d = df[(df["group"] == "TC") & df["gt_present"]]
        data = [d[d["mask"] == m][col].abs().dropna().to_numpy() for m in order]
        ax.boxplot(data, showfliers=False)
        ax.set_xticks(range(1, len(order) + 1)); ax.set_xticklabels(order, rotation=70, fontsize=8)
        ax.set_ylabel("mm"); ax.set_title(title)
    fig.suptitle("Exp 2a: 정답 마스크 교란에 따른 경로 지표 변화 (정답 노이즈 하한)")
    fig.tight_layout()
    fig.savefig(out_dir / "exp2a_noise_floor.png", dpi=130)
    plt.close(fig)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["run", "summarize"])
    ap.add_argument("--splits", nargs="+", default=["calib"])
    ap.add_argument("--max-cases", type=int)
    ap.add_argument("--out", type=Path, default=DEFAULT_DIR)
    ap.add_argument("--allow-test", action="store_true")
    a = ap.parse_args()
    if a.cmd == "run":
        run(a.out, tuple(a.splits), a.max_cases, a.allow_test)
    else:
        print(summarize(a.out).to_string())


if __name__ == "__main__":
    main()
