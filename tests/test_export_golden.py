"""Re-export a BraTS case with the descriptor-driven exporter and compare against tests/golden."""
import json
from pathlib import Path
import numpy as np, pytest
from neuropath3d import BRATS_ROOT
from neuropath3d import export_web as ew
from neuropath3d.descriptor import BRATS
from scripts.snapshot_brats import snapshot, load_js

GOLD = Path(__file__).parent / "golden"
NAME = "BraTS-GLI-02338-100"

def test_pack_labels():
    seg = np.array([0, 1, 4, 3], np.uint8); brain = np.array([0, 1, 1, 0], bool)
    lab, b = ew.pack_labels(seg, brain, "packed3")
    assert b is None and lab.tolist() == [0, 9, 12, 3]
    lab, b = ew.pack_labels(seg, brain, "byte_brain")
    assert lab.tolist() == [0, 1, 4, 3] and b.tolist() == [0, 1, 1, 0]
    with pytest.raises(ValueError):
        ew.pack_labels(seg, brain, "nope")

@pytest.mark.skipif(not (BRATS_ROOT / NAME).exists(), reason="BraTS data missing")
def test_export_matches_golden(tmp_path):
    ew.export_case(NAME, out_dir=tmp_path, legacy_brain_from_seg=True)   # the shipped files predate image_v1 (README 7)
    d = load_js(tmp_path / f"{NAME}.js")
    assert d["meta"]["dataset"] == "brats" and d["meta"]["case_id"] == NAME
    assert [l["id"] for l in d["meta"]["labels"]] == [1, 2, 3, 4]
    gold = json.loads((GOLD / f"brats_{NAME}.json").read_text())
    snap = snapshot(d)
    for k in ("dims", "origin", "spacing", "lab_sha1", "vols_sha1", "stats"):
        assert snap[k] == gold[k], k
    assert snap["meshes"].keys() == gold["meshes"].keys()
    for k, m in gold["meshes"].items():
        assert snap["meshes"][k] == m, k

def test_case_index(tmp_path):
    (tmp_path / "atlas.js").write_text("window.NP_ATLAS={};")
    meta = BRATS.for_case("X-1", title="t").to_dict()
    (tmp_path / "X-1.js").write_text(ew.DATA_PREFIX + '"X-1"]={"name": "X-1", "meta": %s, "dims": [1]};' % json.dumps(meta))
    (tmp_path / "BraTS-old.js").write_text(ew.DATA_PREFIX + '"BraTS-old"]={"name": "BraTS-old", "dims": [1]};')
    assert ew.write_case_index(tmp_path) == ["BraTS-old", "X-1"]
    txt = (tmp_path / "cases.js").read_text()
    assert '"BraTS-old": {"dataset": "brats"' in txt and '"title": "t"' in txt
