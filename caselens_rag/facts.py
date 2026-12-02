"""Level 1: structured facts from the ReMIND clinical XLSX, templated into one Korean fact sheet per patient.

Only sheet 1 is read. The XLSX key "Case Number" ("013") maps to "ReMIND-013".
Output per patient: caselens_docs/cases/<patient>.json and caselens_docs/level1/<patient>.md
(plus a .meta.json sidecar). The fact sheet is metadata, not a clinical record.
"""
from __future__ import annotations

import datetime
import json
import sys
from pathlib import Path

import openpyxl

from . import CLINICAL_XLSX, DOCS_DIR

PATIENTS = ("ReMIND-013", "ReMIND-066", "ReMIND-110")
TCIA_URL = "https://www.cancerimagingarchive.net/collection/remind/"
TCIA_DOI = "10.7937/3RAG-D070"
LABEL = "구조화된 메타데이터 기반 사례 사실표 (임상 기록 아님)"
YESNO = {"Yes": "예", "No": "아니오"}
# Terms that would describe clinical outcomes. They may only occur in the "확인 불가" section.
OUTCOME_TERMS = ("생존", "재발", "예후", "사망", "완치", "합병증", "추적 관찰", "추적관찰")

REQUIRED_COLUMNS = (
    "Case Number", "Laterality", "Previous Craniotomy", "WHO Grade", "Histopathology",
    "IDH-mutant", "1p/19q-codeleted", "MGMT promoter methylation", "Resection after iMRI",
    "Postoperative GTR", "Postoperative < 1mL", "Postoperative 1 to 5 mL", "Postoperative 5 to 25 mL",
    "Intraoperative GTR", "Intraoperative < 1 mL", "Intraoperative 1 to 5 mL", "Intraoperative 5 to 25 mL",
    "Eloquence", "Enhancement", "Tumor Location", "Preoperative Tumor Volume", "Awake Craniotomy",
    "Preoperative MRI scanner", "Tesla",
)
POST_BINS = (("Postoperative GTR", "전절제(GTR), 잔존 종양 없음"), ("Postoperative < 1mL", "1 mL 미만"),
             ("Postoperative 1 to 5 mL", "1~5 mL"), ("Postoperative 5 to 25 mL", "5~25 mL"))
INTRA_BINS = (("Intraoperative GTR", "전절제(GTR), 잔존 종양 없음"), ("Intraoperative < 1 mL", "1 mL 미만"),
              ("Intraoperative 1 to 5 mL", "1~5 mL"), ("Intraoperative 5 to 25 mL", "5~25 mL"))
NOT_AVAILABLE = (
    "서술형 보고서(영상 판독문, 수술 기록, 병리 보고서 전문)",
    "생존 기간 또는 생존 여부",
    "재발 여부와 재발 시점",
    "보조 치료(항암, 방사선) 내역",
    "수술 후 임상 경과와 합병증",
)


def patient_from_case_number(num) -> str:
    return f"ReMIND-{int(str(num)):03d}"


def read_rows(xlsx: Path = CLINICAL_XLSX) -> dict[str, dict]:
    """Sheet 1 only. Returns {patient_id: {column: value}} for all rows with a case number."""
    wb = openpyxl.load_workbook(xlsx, read_only=True, data_only=True)
    try:
        ws = wb.worksheets[0]
        it = ws.iter_rows(values_only=True)
        header = [str(h).strip() if h is not None else "" for h in next(it)]
        missing = [c for c in REQUIRED_COLUMNS if c not in header]
        if missing:
            raise ValueError(f"clinical XLSX is missing columns: {missing}")
        rows = {}
        for r in it:
            if r[0] is None or str(r[0]).strip() == "":
                continue
            rows[patient_from_case_number(r[0])] = dict(zip(header, r))
        return rows
    finally:
        wb.close()


def _yn(v) -> str:
    if v is None or str(v).strip() == "":
        return "기록 없음"
    return YESNO.get(str(v).strip(), str(v).strip())


def _text(v) -> str:
    return "기록 없음" if v is None or str(v).strip() == "" else str(v).strip()


def _bin(row: dict, bins) -> tuple[str, str]:
    """Returns (display, raw). Exactly one flag should be Yes; anything else is reported as such."""
    hit = [name for col, name in bins if str(row.get(col)).strip() == "Yes"]
    raw = ", ".join(f"{col}={row.get(col)}" for col, _ in bins)
    if len(hit) == 1:
        return hit[0], raw
    if not hit:
        return "기록 없음", raw
    return "표시가 둘 이상임: " + ", ".join(hit), raw


def _grade(v) -> str:
    s = _text(v)
    return s if s == "기록 없음" else f"WHO grade {s}"


def _volume(v) -> str:
    return "기록 없음" if v is None else f"{float(v):.1f} mL"


def build_facts(patient: str, row: dict) -> dict:
    """Structured facts with the raw XLSX value and the Korean display text per field."""
    post, post_raw = _bin(row, POST_BINS)
    intra, intra_raw = _bin(row, INTRA_BINS)
    f = {
        "diagnosis": ("진단(병리 조직 유형)", row["Histopathology"], _text(row["Histopathology"])),
        "who_grade": ("WHO 등급", row["WHO Grade"], _grade(row["WHO Grade"])),
        "idh_mutant": ("IDH 변이", row["IDH-mutant"], _yn(row["IDH-mutant"])),
        "codeletion_1p19q": ("1p/19q 공동 결실", row["1p/19q-codeleted"], _yn(row["1p/19q-codeleted"])),
        "mgmt_methylation": ("MGMT 프로모터 메틸화", row["MGMT promoter methylation"], _yn(row["MGMT promoter methylation"])),
        "tumor_location": ("종양 위치", row["Tumor Location"], _text(row["Tumor Location"])),
        "laterality": ("편측(Laterality)", row["Laterality"], {"Left": "왼쪽", "Right": "오른쪽"}.get(str(row["Laterality"]), _text(row["Laterality"]))),
        "eloquence": ("기능 중요 영역(Eloquence)", row["Eloquence"], _yn(row["Eloquence"])),
        "enhancement": ("조영 증강", row["Enhancement"], _yn(row["Enhancement"])),
        "preop_volume_ml": ("수술 전 종양 부피", row["Preoperative Tumor Volume"], _volume(row["Preoperative Tumor Volume"])),
        "reoperation": ("재수술(이전 개두술 있음)", row["Previous Craniotomy"], _yn(row["Previous Craniotomy"])),
        "awake_craniotomy": ("각성 개두술", row["Awake Craniotomy"], _yn(row["Awake Craniotomy"])),
        "resection_after_imri": ("수술 중 MRI 후 추가 절제", row["Resection after iMRI"], _yn(row["Resection after iMRI"])),
        "intraop_residual_bin": ("수술 중 잔존 종양 부피 구간", intra_raw, intra),
        "postop_residual_bin": ("수술 후 잔존 종양 부피 구간", post_raw, post),
        "scanner": ("수술 전 MRI 장비", f"{row['Preoperative MRI scanner']}; Tesla={row['Tesla']}",
                    f"{_text(row['Preoperative MRI scanner'])}, 자기장 세기 {_text(row['Tesla'])} T"),
    }
    return {
        "patient_id": patient,
        "level": 1,
        "label": LABEL,
        "source": {
            "file": CLINICAL_XLSX.name, "sheet": "첫 번째 시트", "case_number": patient.split("-")[1],
            "collection_url": TCIA_URL, "doi": TCIA_DOI, "licence": "CC BY 4.0 (TCIA 데이터셋 라이선스)",
        },
        "follow_up_meaning": "표의 'Follow-Up'은 절제 범위(잔존 종양 부피 구간)만 뜻하며 임상 경과가 아님",
        "facts": {k: {"label": v[0], "raw": v[1], "display": v[2]} for k, v in f.items()},
        "not_available": list(NOT_AVAILABLE),
    }


def render_markdown(sheet: dict) -> str:
    """Korean templated text. Each '##' section is one chunk (field group)."""
    p = sheet["patient_id"]
    d = {k: v["display"] for k, v in sheet["facts"].items()}
    na = "\n".join(f"- {x}" for x in sheet["not_available"])
    return f"""# {p} 사례 사실표 (Level 1)

**{LABEL}**
이 문서는 TCIA ReMIND 임상 데이터 표(XLSX)의 값을 정해진 문장 틀에 넣어 만든 것입니다. 서술형 보고서가 아닙니다. 출처: {sheet['source']['file']}, 사례 번호 {sheet['source']['case_number']} (TCIA DOI {TCIA_DOI}).

## 진단 ({p})
{p}의 병리 조직 유형은 {d['diagnosis']}이고, 표에 기록된 {d['who_grade']}입니다.

## 분자 표지자 ({p})
{p}의 IDH 변이는 "{d['idh_mutant']}", 1p/19q 공동 결실은 "{d['codeletion_1p19q']}", MGMT 프로모터 메틸화는 "{d['mgmt_methylation']}"로 기록되어 있습니다.

## 위치와 영상 소견 ({p})
{p}의 종양 위치는 {d['tumor_location']}이고, 편측은 {d['laterality']}입니다. 기능 중요 영역(eloquence) 여부는 "{d['eloquence']}", 조영 증강 여부는 "{d['enhancement']}"입니다. 수술 전 종양 부피는 {d['preop_volume_ml']}입니다.

## 수술 정보 ({p})
{p}의 재수술(이전 개두술) 여부는 "{d['reoperation']}", 각성 개두술 여부는 "{d['awake_craniotomy']}"입니다.

## 절제 범위 ({p})
표의 'Follow-Up'에 해당하는 항목은 절제 범위만 나타내며 임상 경과가 아닙니다. 수술 중 MRI 후 추가 절제는 "{d['resection_after_imri']}"입니다. 수술 중 MRI 기준 잔존 종양 부피 구간은 {d['intraop_residual_bin']}, 수술 후 잔존 종양 부피 구간은 {d['postop_residual_bin']}입니다.

## 촬영 장비 ({p})
{p}의 수술 전 MRI 장비는 {d['scanner']}입니다.

## 확인 불가 항목 ({p})
이 사례 사실표와 원본 표에는 다음 정보가 없습니다. 이 정보는 확인할 수 없습니다.
{na}
"""


def write_all(patients=PATIENTS, out_dir: Path = DOCS_DIR, xlsx: Path = CLINICAL_XLSX) -> list[str]:
    rows = read_rows(xlsx)
    today = datetime.date.today().isoformat()
    (out_dir / "cases").mkdir(parents=True, exist_ok=True)
    (out_dir / "level1").mkdir(parents=True, exist_ok=True)
    done = []
    for p in patients:
        if p not in rows:
            raise KeyError(f"{p} not found in {xlsx.name}")
        sheet = build_facts(p, rows[p])
        (out_dir / "cases" / f"{p}.json").write_text(json.dumps(sheet, ensure_ascii=False, indent=2), encoding="utf-8")
        md_path = out_dir / "level1" / f"{p}.md"
        md_path.write_text(render_markdown(sheet), encoding="utf-8")
        meta = {
            "doc_id": f"L1-{p}", "level": 1, "doc_type": "case_fact_sheet",
            "title": f"{p} 사례 사실표 ({LABEL})", "source_url": TCIA_URL, "doi": TCIA_DOI,
            "licence": "CC BY 4.0", "licence_verified": True, "quote_only": False,
            "case_ids": [p], "language": "ko", "retrieved_at": today, "file": md_path.name,
        }
        md_path.with_suffix(".meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
        done.append(p)
    return done


def load_fact_sheet(patient: str, docs_dir: Path = DOCS_DIR) -> dict:
    return json.loads((docs_dir / "cases" / f"{patient}.json").read_text(encoding="utf-8"))


if __name__ == "__main__":
    print("written:", write_all())
    sys.exit(0)
