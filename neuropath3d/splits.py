"""환자 단위 학습/보정/시험 분할.
같은 환자의 모든 시점(폴더 이름 끝의 100, 101, ...)은 반드시 같은 집합에 들어간다.
분할은 시드로 결정되고, 결과는 JSON 하나로 고정해 두고 다시 만들지 않는다.

사용: python -m neuropath3d.splits [--seed 42] [--out 경로.json] [--force]
기본 비율(70/15/15)과 시드는 기획서의 제안값이며 사용자가 바꿀 수 있다."""
import argparse, hashlib, json
from pathlib import Path
import numpy as np
import pandas as pd
from . import OUT_ROOT

SCHEMA = "neuropath.patient_splits.v1"
DEFAULT_OUT = OUT_ROOT / "splits" / "patient_splits.json"
FRACTIONS = {"test": 0.15, "calib": 0.15}      # 나머지는 학습/검증(train_val)
N_FOLDS = 5


def patient_id(case_name: str) -> str:
    """'BraTS-GLI-00005-100' -> '00005'"""
    parts = case_name.split("-")
    if len(parts) < 4:
        raise ValueError(f"케이스 이름 형식이 이상해요: {case_name}")
    return parts[2]


def patient_table(case_list: pd.DataFrame) -> pd.DataFrame:
    """환자 단위 표: 케이스 수, 절제강 유무(어느 시점이든), 코어 유무."""
    d = case_list.copy()
    d["patient"] = d["case"].map(patient_id)
    d["has_rc"] = d["vox_label4"] > 0
    d["has_core"] = (d["vox_label1"] + d["vox_label3"]) > 0
    g = d.groupby("patient").agg(n_cases=("case", "size"), any_rc=("has_rc", "any"), any_core=("has_core", "any")).reset_index()
    g["n_bucket"] = g["n_cases"].clip(upper=3)           # 1, 2, 3개 이상
    g["stratum"] = g["any_rc"].astype(int).astype(str) + "_" + g["n_bucket"].astype(str)
    return g


def make_splits(case_list: pd.DataFrame, seed: int = 42, fractions=None, n_folds: int = N_FOLDS) -> dict:
    fr = dict(FRACTIONS if fractions is None else fractions)
    pt = patient_table(case_list)
    rng = np.random.RandomState(seed)
    assign = {}
    for stratum, grp in pt.groupby("stratum"):
        pats = sorted(grp["patient"].tolist())
        rng.shuffle(pats)
        n = len(pats)
        n_test = int(round(n * fr["test"]))
        n_cal = int(round(n * fr["calib"]))
        for i, p in enumerate(pats):
            if i < n_test:
                assign[p] = "test"
            elif i < n_test + n_cal:
                assign[p] = "calib"
            else:
                assign[p] = "train_val"
        # train_val은 층 안에서 라운드로빈으로 fold를 나눈다
        tv = [p for p in pats if assign[p] == "train_val"]
        for i, p in enumerate(tv):
            assign[p] = f"train_val:fold{i % n_folds}"
    out = {"test": [], "calib": [], "train_val": {f"fold{k}": [] for k in range(n_folds)}}
    for p, a in sorted(assign.items()):
        if a == "test":
            out["test"].append(p)
        elif a == "calib":
            out["calib"].append(p)
        else:
            out["train_val"][a.split(":")[1]].append(p)
    case_to = {}
    for c in case_list["case"]:
        a = assign[patient_id(c)]
        case_to[c] = a
    digest = hashlib.sha256("\n".join(sorted(case_list["case"])).encode()).hexdigest()[:16]
    return {"schema": SCHEMA, "seed": seed, "fractions": {**fr, "train_val": round(1 - fr["test"] - fr["calib"], 4)},
            "n_folds": n_folds, "case_list_sha256_16": digest,
            "n_patients": len(assign), "n_cases": len(case_list),
            "stratification": "any_rc x min(n_cases, 3)", **out, "case_split": case_to}


def verify_splits(splits: dict, case_list: pd.DataFrame) -> None:
    """누수와 누락을 검사한다. 문제가 있으면 AssertionError."""
    sets = {"test": set(splits["test"]), "calib": set(splits["calib"])}
    for k, v in splits["train_val"].items():
        sets[f"train_val:{k}"] = set(v)
    names = list(sets)
    for i, a in enumerate(names):
        for b in names[i + 1:]:
            both = sets[a] & sets[b]
            assert not both, f"환자가 {a}와 {b}에 동시에 있어요: {sorted(both)[:5]}"
    all_patients = set().union(*sets.values())
    expected = set(case_list["case"].map(patient_id))
    assert all_patients == expected, f"환자 누락/초과: {len(expected - all_patients)}명 누락, {len(all_patients - expected)}명 초과"
    for c in case_list["case"]:
        p = patient_id(c)
        s = splits["case_split"][c]
        key = "test" if s == "test" else "calib" if s == "calib" else s
        assert p in sets[key], f"{c}의 분할 표기({s})가 환자 목록과 달라요"
    # 한 환자의 모든 케이스는 같은 분할
    by_patient = {}
    for c, s in splits["case_split"].items():
        by_patient.setdefault(patient_id(c), set()).add(s)
    bad = [p for p, v in by_patient.items() if len(v) > 1]
    assert not bad, f"같은 환자의 케이스가 다른 분할에 있어요: {bad[:5]}"


def load_splits(path: Path = DEFAULT_OUT) -> dict:
    return json.loads(Path(path).read_text())


def cases_in(splits: dict, which) -> list:
    """which: 'test', 'calib', 'train_val' 중 하나 이상. 해당 분할에 속한 케이스 이름 목록(정렬)."""
    which = {which} if isinstance(which, str) else set(which)
    return sorted(c for c, s in splits["case_split"].items() if s.split(":")[0] in which)


def summarize(splits: dict, case_list: pd.DataFrame) -> pd.DataFrame:
    d = case_list.copy()
    d["split"] = d["case"].map(splits["case_split"]).str.split(":").str[0]
    d["patient"] = d["case"].map(patient_id)
    d["has_rc"] = d["vox_label4"] > 0
    d["has_core"] = (d["vox_label1"] + d["vox_label3"]) > 0
    g = d.groupby("split").agg(patients=("patient", "nunique"), cases=("case", "size"),
                               rc_share=("has_rc", "mean"), core_share=("has_core", "mean")).round(3)
    return g.loc[["train_val", "calib", "test"]]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT)
    ap.add_argument("--force", action="store_true", help="이미 있는 분할 파일을 덮어쓴다(시험 집합이 바뀌므로 권장하지 않음)")
    a = ap.parse_args()
    if a.out.exists() and not a.force:
        raise SystemExit(f"{a.out} 가 이미 있어요. 분할은 한 번 만들면 고정해야 해서 덮어쓰지 않았어요(--force로 강제 가능).")
    cl = pd.read_csv(OUT_ROOT / "case_list.csv")
    sp = make_splits(cl, seed=a.seed)
    verify_splits(sp, cl)
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_text(json.dumps(sp, ensure_ascii=False, indent=1))
    print(summarize(sp, cl).to_string())
    print("fold별 환자 수:", {k: len(v) for k, v in sp["train_val"].items()})
    print("저장:", a.out)


if __name__ == "__main__":
    main()
