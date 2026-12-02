import json, pytest
from dataclasses import replace
from neuropath3d.descriptor import BRATS, Descriptor, Label, Modality, label_groups
from neuropath3d.case import LABELS, LABEL_GROUPS, MODALITIES
from neuropath3d.viewer import LABEL_OPACITY

def test_brats_matches_old_constants():
    assert {l.id for l in BRATS.labels} == set(LABELS)
    assert {l.id: l.opacity for l in BRATS.labels} == LABEL_OPACITY
    assert [m.key for m in BRATS.modalities] == MODALITIES == ["t1c", "t1n", "t2f", "t2w"]
    assert [m.canonical for m in BRATS.modalities] == ["t1ce", "t1", "flair", "t2"]
    g = label_groups(BRATS)
    assert g["core"] == LABEL_GROUPS["TC"] and g["all"] == (1, 2, 3, 4)

def test_round_trip():
    d = BRATS.for_case("BraTS-X", title="x")
    again = Descriptor.from_json(d.to_json())
    assert again == d and again.case_id == "BraTS-X" and again.siblings == ["BraTS-X"]
    json.loads(d.to_json())

def test_duplicate_id_and_key():
    bad = replace(BRATS, labels=BRATS.labels + [Label(3, "x", "x", "#000000", 0.5, "tumor")])
    with pytest.raises(ValueError, match="duplicate label id"):
        bad.validate()
    bad = replace(BRATS, labels=BRATS.labels + [Label(5, "et", "x", "#000000", 0.5, "tumor")])
    with pytest.raises(ValueError, match="duplicate label key"):
        bad.validate()

def test_unknown_role():
    bad = replace(BRATS, labels=[Label(1, "a", "a", "#000000", 0.5, "banana")])
    with pytest.raises(ValueError, match="role"):
        bad.validate()

def test_label_id_limits():
    big = [Label(255, "a", "a", "#000000", 0.5, "structure")]
    with pytest.raises(ValueError, match="out of range"):
        replace(BRATS, labels=big, lab_format="byte_brain", focus={"default": "g", "groups": {"g": ["a"]}}).validate()
    ok = [Label(254, "a", "a", "#000000", 0.5, "structure")]
    replace(BRATS, labels=ok, lab_format="byte_brain", focus={"default": "g", "groups": {"g": ["a"]}}).validate()
    with pytest.raises(ValueError, match="out of range"):   # packed3 holds label ids 1..7 only
        replace(BRATS, labels=ok, focus={"default": "g", "groups": {"g": ["a"]}}).validate()

def test_focus_and_default_modality_checked():
    with pytest.raises(ValueError, match="unknown label key"):
        replace(BRATS, focus={"default": "g", "groups": {"g": ["nope"]}}).validate()
    with pytest.raises(ValueError, match="default_modality"):
        replace(BRATS, default_modality="pet").validate()

def test_viewer_default_meta_matches_python():
    """app.js BRATS_DEFAULT_META must equal neuropath3d.descriptor.BRATS (case-specific fields aside)."""
    from pathlib import Path
    src = (Path(__file__).resolve().parents[1] / "neuropath_web" / "app.js").read_text(encoding="utf-8")
    block = src.split("/* BRATS_DEFAULT_META_BEGIN */")[1].split("/* BRATS_DEFAULT_META_END */")[0]
    js = json.loads(block.split("=", 1)[1].strip().rstrip(";"))
    py = BRATS.to_dict()
    for k in ("case_id", "patient_id", "timepoint", "siblings"):
        py.pop(k)
    assert js == py
