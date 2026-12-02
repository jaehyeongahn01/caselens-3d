"""Phase 4 파이프라인 점검(가상 앙상블).
정답을 교란해서 만든 '가상 모델'로 Mode A 오차, 국소 불확실성, 앙상블 변동, 영향도 민감도를 한 번에 계산하고
Exp 3 방식의 비교표(Spearman, AUROC, 쌍체 ΔAUROC, 상위 20% 선별 재현율)를 만든다.

중요: 가상 앙상블은 정답을 중심으로 만들어서 불확실성과 오차의 관계가 실제 모델과 다르다.
이 결과는 코드가 끝까지 돌고 통계 절차가 작동하는지 보려는 용도이고, 연구 결과로 쓰지 않는다.
시험 집합은 열지 않는다(보정 집합만 사용)."""
import argparse, json, sys, time, traceback
from pathlib import Path
import numpy as np
import pandas as pd
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from neuropath3d import OUT_ROOT
from neuropath3d.case import load_case
from neuropath3d.splits import load_splits, cases_in, patient_id
from neuropath3d import seg_metrics as sm
from neuropath3d.prop.pathset import make_pathset
from neuropath3d.prop.modeA import mode_a_table
from neuropath3d.prop.geometry import PathSamples
from neuropath3d.prop.synthetic import synthetic_ensemble
from neuropath3d.prop.local_unc import UncContext, local_metrics, member_variation
from neuropath3d.prop.sensitivity import sensitivity, error_attribution, attribution_agreement
from neuropath3d.prop import stats

OUT = OUT_ROOT / "phase4_dev" / "dryrun_synthetic"
PREDICTORS = ["dice_tc", "U_glob", "U_bnd", "U_path", "U_contact", "F_hi", "sigma_d", "sigma_l", "S_d_vox", "S_l_vox", "S_d_patch", "S_l_patch"]
# Dice는 높을수록 좋으므로 오차 예측 점수로는 부호를 뒤집어 쓴다
SIGN = {"dice_tc": -1.0}


def build_rows(name, bias_mm, member_mm, K=5):
    case = load_case(name)
    paths, info = make_pathset(case, "TC", n_select=16)
    if paths is None:
        return []
    seed = int(name.split("-")[2]) * 10 + int(name.split("-")[3]) % 10
    ens = synthetic_ensemble(case, K=K, bias_mm=bias_mm, member_mm=member_mm, seed=seed)
    samples = {p.name: PathSamples(case, p) for p in paths}
    t = mode_a_table(case, paths, {"GT": case.seg, "PRED": ens["pred_seg"]}, groups=("TC",))
    t = t[t["mask"] == "PRED"].set_index("path")
    ctx = UncContext(case, ens["P"]["TC"])
    members_tc = [np.isin(m, (1, 3)) for m in ens["members"]]
    mv = member_variation(case, members_tc, paths, samples)
    dice_tc = sm.dice(ctx.Mhat, case.group_mask("TC"))
    rows = []
    for p in paths:
        lm = local_metrics(ctx, p, r=4.0, w=3.0, rho=5.0, tau_u=0.5, samples=samples[p.name])
        s, _, pt = sensitivity(case, samples[p.name], ctx.Mhat, ctx.P, ctx.sdf, w=3.0, patch=3)
        ag = attribution_agreement(pt, error_attribution(samples[p.name], ctx.Mhat, case.group_mask('TC'), patch=3), 'd')
        r = t.loc[p.name]
        rows.append(dict(case=name, patient=patient_id(name), path=p.name, path_length_mm=p.length,
                         e_depth=r["e_depth_mm"], e_trav=r["e_traversal_mm"], contact_flip=r["contact_flip"],
                         dice_tc=dice_tc, U_glob=ctx.U_glob, U_bnd=ctx.U_bnd(3.0), **lm,
                         sigma_d=mv[p.name]["d_std"], sigma_l=mv[p.name]["l_std"],
                         S_d_vox=s["S_d_vox"], S_l_vox=s["S_l_vox"], S_d_patch=s["S_d_patch"], S_l_patch=s["S_l_patch"],
                         attr_top1_in_top3=ag["top1_in_top3"], attr_spearman=ag["spearman"], attr_n_patches=ag["n_patches"]))
    return rows


def recall_at_top(df, score, label, frac=0.2):
    d = df[[score, label]].dropna()
    if d[label].sum() == 0:
        return np.nan
    k = max(int(round(frac * len(d))), 1)
    top = d.sort_values(score, ascending=False).head(k)
    return float(top[label].sum() / d[label].sum())


def analyze(df, tau_mm, B):
    out = []
    for outcome, col in (("depth", "e_depth"), ("traversal", "e_trav")):
        d = df.copy()
        d["abs_err"] = d[col].abs()
        d["big"] = d["abs_err"] > tau_mm
        for pr in PREDICTORS:
            d[f"s_{pr}"] = SIGN.get(pr, 1.0) * d[pr]
        for pr in PREDICTORS:
            sp = stats.spearman_ci(d.assign(x=d[f"s_{pr}"]), "x", "abs_err", B=B)
            au = stats.auroc_ci(d.assign(x=d[f"s_{pr}"]), "x", "big", B=B)
            out.append(dict(outcome=outcome, predictor=pr, n=int(d[[f"s_{pr}", "abs_err"]].dropna().shape[0]),
                            spearman=sp[0], sp_lo=sp[1], sp_hi=sp[2], auroc=au[0], au_lo=au[1], au_hi=au[2],
                            recall_top20=recall_at_top(d.assign(x=d[f"s_{pr}"]), "x", "big"), big_rate=float(d["big"].mean())))
        for a in ("U_path", "S_d_patch" if outcome == "depth" else "S_l_patch"):
            da = stats.delta_auroc_ci(d.assign(a=d[f"s_{a}"], b=d["s_U_glob"]), "a", "b", "big", B=B)
            out.append(dict(outcome=outcome, predictor=f"{a} - U_glob (ΔAUROC)", n=len(d), auroc=da[0], au_lo=da[1], au_hi=da[2]))
    return pd.DataFrame(out)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--n-patients", type=int, default=30)
    ap.add_argument("--bias-mm", type=float, default=1.0)
    ap.add_argument("--member-mm", type=float, default=0.7)
    ap.add_argument("--tau-mm", type=float, default=1.0, help="큰 오차 기준(가상 오차가 작아서 기본 1 mm)")
    ap.add_argument("--boot", type=int, default=300)
    a = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "README.txt").write_text("가상 앙상블(정답 교란)로 만든 파이프라인 점검 결과입니다. 연구 결과가 아닙니다.\n"
                                    f"설정: bias_mm={a.bias_mm}, member_mm={a.member_mm}, K=5, tau_mm={a.tau_mm}, 보정 집합만 사용\n")
    names, seen = [], set()
    for c in cases_in(load_splits(), "calib"):
        p = patient_id(c)
        if p not in seen:
            seen.add(p); names.append(c)
        if len(names) >= a.n_patients * 3:
            break
    rows, used = [], 0
    for name in names:
        if used >= a.n_patients:
            break
        t0 = time.time()
        try:
            r = build_rows(name, a.bias_mm, a.member_mm)
        except Exception:
            print("오류", name, traceback.format_exc().strip().splitlines()[-1], flush=True)
            continue
        if r:
            rows += r; used += 1
        print(f"[{used}/{a.n_patients}] {name} {'건너뜀(목표점 미정의)' if not r else ''} {time.time() - t0:.1f}s", flush=True)
    df = pd.DataFrame(rows)
    df.to_csv(OUT / "dryrun_rows.csv", index=False)
    res = analyze(df, a.tau_mm, a.boot)
    res.to_csv(OUT / "dryrun_analysis.csv", index=False, encoding="utf-8-sig")
    pd.set_option("display.width", 220)
    print(res.round(3).to_string(index=False))
    ok = df["attr_top1_in_top3"].dropna()
    print(f"\n[비순환 검증] 실제 오차를 가장 크게 바꾸는 패치가 예측 기여도 상위 3개에 든 경로 비율: {ok.mean():.3f} (n={len(ok)}, 무작위 기준은 패치 수에 따라 다름)")
    print(f"경로 {len(df)}개, 환자 {df['patient'].nunique()}명, 큰 오차(깊이) 비율 {(df['e_depth'].abs() > a.tau_mm).mean():.3f}, 접촉 불일치 {(df['contact_flip'] != 'none').mean():.3f}")


if __name__ == "__main__":
    main()
