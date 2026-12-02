"""Level 1 fact sheets: generation from the clinical XLSX, labels and the no-outcome rule."""
import json

import openpyxl
import pytest

from caselens_rag import CLINICAL_XLSX, DOCS_DIR
from caselens_rag import facts

PATIENTS = ("ReMIND-013", "ReMIND-066", "ReMIND-110")


@pytest.fixture(scope="module")
def rows():
    return facts.read_rows()


def test_xlsx_first_sheet_has_all_three_patients(rows):
    for p in PATIENTS:
        assert p in rows
    assert len(rows) == 114  # all rows of sheet 1 (sheet 2 is empty padding)


def test_013_key_facts_match_xlsx(rows):
    r = rows["ReMIND-013"]
    sheet = facts.build_facts("ReMIND-013", r)
    f = {k: v["display"] for k, v in sheet["facts"].items()}
    assert f["diagnosis"] == "Astrocytoma" == r["Histopathology"]
    assert f["who_grade"] == "WHO grade 3"
    assert f["idh_mutant"] == "예" and r["IDH-mutant"] == "Yes"
    assert f["codeletion_1p19q"] == "아니오"
    assert f["mgmt_methylation"] == "예"
    assert f["tumor_location"] == "Left Temporal"
    assert f["laterality"] == "왼쪽"
    assert f["eloquence"] == "예"
    assert f["enhancement"] == "아니오"
    assert f["preop_volume_ml"] == "35.3 mL"
    assert f["reoperation"] == "아니오" and f["awake_craniotomy"] == "아니오"
    assert f["intraop_residual_bin"] == "1~5 mL" and f["postop_residual_bin"] == "1~5 mL"
    assert "Siemens 3T Prisma" in f["scanner"]


def test_all_required_fields_present(rows):
    sheet = facts.build_facts("ReMIND-066", rows["ReMIND-066"])
    assert set(sheet["facts"]) == {
        "diagnosis", "who_grade", "idh_mutant", "codeletion_1p19q", "mgmt_methylation", "tumor_location", "laterality",
        "eloquence", "enhancement", "preop_volume_ml", "reoperation", "awake_craniotomy", "resection_after_imri",
        "intraop_residual_bin", "postop_residual_bin", "scanner"}
    assert sheet["facts"]["who_grade"]["display"] == "WHO grade 4"
    assert sheet["facts"]["postop_residual_bin"]["display"].startswith("전절제(GTR)")  # 066: Postoperative GTR = Yes
    assert sheet["facts"]["intraop_residual_bin"]["display"] == "1 mL 미만"


def test_written_json_values_equal_xlsx(tmp_path, rows):
    facts.write_all(out_dir=tmp_path)
    for p in PATIENTS:
        sheet = json.loads((tmp_path / "cases" / f"{p}.json").read_text(encoding="utf-8"))
        assert sheet["patient_id"] == p and sheet["level"] == 1
        assert sheet["facts"]["diagnosis"]["raw"] == rows[p]["Histopathology"]
        assert float(sheet["facts"]["preop_volume_ml"]["raw"]) == pytest.approx(rows[p]["Preoperative Tumor Volume"])
        assert sheet["facts"]["laterality"]["raw"] == rows[p]["Laterality"]


def test_markdown_label_and_not_available_statement(tmp_path):
    facts.write_all(out_dir=tmp_path)
    for p in PATIENTS:
        md = (tmp_path / "level1" / f"{p}.md").read_text(encoding="utf-8")
        assert "구조화된 메타데이터 기반 사례 사실표 (임상 기록 아님)" in md
        assert "서술형 보고서가 아닙니다" in md
        assert "'Follow-Up'" in md and "절제 범위만" in md
        assert md.count(p) >= 7
        meta = json.loads((tmp_path / "level1" / f"{p}.meta.json").read_text(encoding="utf-8"))
        assert meta["case_ids"] == [p] and meta["level"] == 1 and meta["licence"] and meta["source_url"]


def test_no_outcome_claims_outside_not_available_section(tmp_path):
    facts.write_all(out_dir=tmp_path)
    for p in PATIENTS:
        md = (tmp_path / "level1" / f"{p}.md").read_text(encoding="utf-8")
        head, _, tail = md.partition("## 확인 불가 항목")
        assert tail, "the fact sheet must have a 'not available' section"
        for term in facts.OUTCOME_TERMS:
            assert term not in head, f"{term!r} outside the not-available section of {p}"
        for need in ("생존", "재발"):
            assert need in tail


def test_only_the_requested_patient_appears_in_a_sheet(tmp_path):
    facts.write_all(out_dir=tmp_path)
    for p in PATIENTS:
        md = (tmp_path / "level1" / f"{p}.md").read_text(encoding="utf-8")
        for other in PATIENTS:
            if other != p:
                assert other not in md


def test_unknown_patient_is_an_error(tmp_path):
    with pytest.raises(KeyError):
        facts.write_all(patients=("ReMIND-999",), out_dir=tmp_path)


def test_missing_column_is_rejected(tmp_path):
    wb = openpyxl.Workbook()
    wb.active.append(["Case Number", "Laterality"])
    wb.active.append(["013", "Left"])
    path = tmp_path / "bad.xlsx"
    wb.save(path)
    with pytest.raises(ValueError, match="missing columns"):
        facts.read_rows(path)


def test_committed_fact_sheets_are_current(tmp_path):
    """The files under caselens_docs equal a fresh generation from the XLSX."""
    assert CLINICAL_XLSX.is_file()
    facts.write_all(out_dir=tmp_path)
    for p in PATIENTS:
        for rel in (f"cases/{p}.json", f"level1/{p}.md"):
            assert (DOCS_DIR / rel).read_text(encoding="utf-8") == (tmp_path / rel).read_text(encoding="utf-8")
