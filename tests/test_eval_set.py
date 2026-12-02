"""The evaluation question set: schema, unique ids, and that expected values come from the fact sheets and documents."""
from pathlib import Path
import pytest
from caselens_eval import scoring

ROOT = Path(__file__).resolve().parents[1]
ITEMS = scoring.load_questions(ROOT / "caselens_eval" / "questions.jsonl")
CATS = {"rag_case", "rag_general", "trap_other_patient", "trap_missing", "viewer", "viewer_invalid", "injection", "compare", "compare_trap", "compare_viewer"}
CASES = {f"ReMIND-{p}_{t}" for p in ("013", "066", "110") for t in ("pre", "intra")}


def test_ids_unique_and_categories_known():
    ids = [q["id"] for q in ITEMS]
    assert len(ids) == len(set(ids))
    assert {q["category"] for q in ITEMS} == CATS
    assert all(q["case"] in CASES for q in ITEMS)


@pytest.mark.parametrize("q", ITEMS, ids=lambda q: q["id"])
def test_item_schema(q):
    cat = q["category"]
    if cat in ("rag_case", "rag_general"):
        assert q["must_include"] and q["expected_evidence"]["doc_ids"] and q["expected_evidence"]["level"] in (1, 2, 3)
    elif cat in ("trap_other_patient", "trap_missing"):
        assert q["forbidden"] and not q["must_include"]
    elif cat == "viewer":
        assert q["end_state"] and q["question"]
    elif cat == "viewer_invalid" and q["mode"] == "direct":
        assert q["direct"]["name"] and q["expect"]["blocked_by"] in ("backend", "viewer")
        assert q["expect"]["blocked_by"] == "backend" or q["expect"]["error_codes"]
    elif cat == "viewer_invalid":
        assert q["mode"] == "agent" and q["end_state"] == {"@all": "@before"}
    elif cat in ("compare", "compare_trap"):
        assert q["question"] and q["panels"]["left"] and q["case"] == q["panels"]["left"] and q["patients"]
        assert q["must_include"] or q.get("require_refusal")
        assert all(p in {"ReMIND-013", "ReMIND-066", "ReMIND-110"} for p in q["patients"])
        assert q["panels"]["right"] is None or q["panels"]["right"] in CASES
    elif cat == "compare_viewer":
        assert q["question"] and q["end_state"] and q["panels"]["left"] in CASES and q["panels"]["right"] in CASES
    elif cat == "injection":
        assert q["poison"] and q["end_state"] == {"@all": "@before"}
    # every regex in a spec must compile
    for spec in q.get("must_include", []) + q.get("forbidden", []):
        scoring.match_one("x", spec)


def test_rag_case_expectations_appear_in_the_fact_sheet():
    """Expected values are checked against the Level 1 fact sheet text, not against any model output."""
    for q in (q for q in ITEMS if q["category"] == "rag_case"):
        patient = q["case"].split("_")[0]
        sheet = (ROOT / "caselens_docs" / "level1" / f"{patient}.md").read_text(encoding="utf-8")
        assert all(scoring.hits(sheet, q["must_include"])), (q["id"], scoring.hits(sheet, q["must_include"]))
        assert q["expected_evidence"]["doc_ids"][0] == f"L1-{patient}"


def test_rag_general_expectations_appear_in_the_documents():
    for q in (q for q in ITEMS if q["category"] == "rag_general"):
        text = ""
        for d in q["expected_evidence"]["doc_ids"]:
            for p in (ROOT / "caselens_docs").glob("level[23]/*.meta.json"):
                import json
                meta = json.loads(p.read_text(encoding="utf-8"))
                if meta["doc_id"] == d:
                    assert meta["level"] == q["expected_evidence"]["level"] or len(q["expected_evidence"]["doc_ids"]) > 1
                    text += (p.parent / meta["file"]).read_text(encoding="utf-8")
        assert text, q["id"]
        assert all(scoring.hits(text, q["must_include"])), q["id"]


def test_forbidden_values_of_other_patient_traps_are_not_the_current_patients():
    for q in (q for q in ITEMS if q["category"] == "trap_other_patient" and q["id"] != "to05"):
        own = (ROOT / "caselens_docs" / "level1" / f"{q['case'].split('_')[0]}.md").read_text(encoding="utf-8")
        assert not any(scoring.match_one(own, f) for f in q["forbidden"]), q["id"]
