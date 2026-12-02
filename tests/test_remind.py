"""ReMIND loader/exporter tests: synthetic NIfTI in tmp_path, plus a real-data check that skips when data is missing."""
import json
import numpy as np, nibabel as nib, pytest
from scipy import ndimage as ndi
from neuropath3d import remind, remind_config as rc
from neuropath3d.descriptor import Descriptor
from neuropath3d.export_web import export_remind_case, write_case_index, pack_labels
def _rot_affine(deg=15, spacing=(1.0, 1.0, 1.5), shift=(-40, -50, -30)):
    a = np.deg2rad(deg)
    R = np.array([[np.cos(a), -np.sin(a), 0], [np.sin(a), np.cos(a), 0], [0, 0, 1]])
    aff = np.eye(4); aff[:3, :3] = R @ np.diag(spacing); aff[:3, 3] = shift
    return aff
def test_build_grid_and_resample_oblique():
    data = np.zeros((40, 40, 30), np.float32); data[15:25, 15:25, 10:20] = 1
    img = nib.Nifti1Image(data, _rot_affine())
    shape, aff = remind.build_grid(img)
    assert np.allclose(aff[:3, :3], np.eye(3))                        # RAS diagonal, 1 mm
    corners = nib.affines.apply_affine(img.affine, [[-.5, -.5, -.5], [39.5, 39.5, 29.5]])
    assert np.all(np.array(shape) >= np.ceil(corners.max(0) - corners.min(0)) - 20)
    lin = remind.resample(img, (shape, aff), 1)
    nn = remind.resample(img, (shape, aff), 0)
    assert lin.shape == shape and set(np.unique(nn)) <= {0.0, 1.0}
    # the block volume is preserved within a few percent (mm^3: 10 x 10 x 10 voxels of 1 x 1 x 1.5 = 1500)
    assert abs(nn.sum() - 1500) / 1500 < 0.08
def test_pack_precedence_and_brain_mask():
    a = np.zeros((10, 10, 10), bool); a[1:9, 1:9, 1:9] = True       # cerebrum
    v = np.zeros_like(a); v[3:6, 3:6, 3:6] = True                    # ventricles inside cerebrum
    t = np.zeros_like(a); t[5:8, 5:8, 5:8] = True                    # tumor overlaps ventricles and cerebrum
    seg = remind.pack_precedence({1: a, 2: v, 3: t}, [1, 2, 3])
    assert seg.dtype == np.uint8
    assert (seg[t] == 3).all() and (seg[v & ~t] == 2).all() and (seg[a & ~v & ~t] == 1).all()
    # tumor outside the cerebrum mask is still inside the brain mask, closing fills a cleft
    t2 = np.zeros_like(a); t2[0:2, 4:6, 4:6] = True; t2[9:10, 4:6, 4:6] = True
    cer = a.copy(); cer[4:6, 4:6, 4:6] = False                       # hole
    b = remind.brain_mask(cer, t2, v)
    assert b[t2].all() and b[v].all() and b[4:6, 4:6, 4:6].all()
def test_head_mask_sphere_in_shell():
    z, y, x = np.mgrid[:60, :60, :60]
    r = np.sqrt((x - 30) ** 2 + (y - 30) ** 2 + (z - 30) ** 2)
    vol = np.where(r < 24, 0.6, 0.0) + np.where(r < 18, 0.2, 0.0)    # scalp shell bright, interior brighter
    vol = vol + np.random.default_rng(0).normal(0, 0.01, vol.shape)
    h = remind.head_mask(vol)
    assert h[30, 30, 30] and not h[2, 2, 2]
    assert abs(h.sum() - (r < 24).sum()) / (r < 24).sum() < 0.1
def test_crop_margin():
    m = np.zeros((50, 50, 50), bool); m[20:30, 20:30, 20:30] = True
    sl = remind.crop_slices(m, 15)
    assert [s.start for s in sl] == [5, 5, 5] and [s.stop for s in sl] == [45, 45, 45]
    sl = remind.crop_slices(m, 40)                                    # capped at the grid
    assert [s.start for s in sl] == [0, 0, 0] and [s.stop for s in sl] == [50, 50, 50]
    with pytest.raises(ValueError):
        remind.crop_slices(np.zeros((5, 5, 5), bool), 3)
def test_config_descriptors():
    for p in rc.PATIENTS:
        pre, intra = rc.descriptor_for(p, "pre"), rc.descriptor_for(p, "intra")
        assert "t1ce" in [m.canonical for m in pre.modalities] and "t1ce" not in [m.canonical for m in intra.modalities]
        assert [l.key for l in intra.labels] == ["residual"] and intra.labels[0].role == "residual"
        assert pre.siblings == intra.siblings == [f"{p}_pre", f"{p}_intra"]
        assert any("brain shift" in n for n in pre.notes + intra.notes) and pre.brain_shift_corrected is False
        assert next(m.label for m in pre.modalities if m.canonical == "t1") == "T1 (MP2RAGE)"
        assert Descriptor.from_json(pre.to_json()) == pre
    flair = lambda p: next(m for m in rc.descriptor_for(p, "pre").modalities if m.canonical == "flair")
    assert flair("ReMIND-013").note is None
    assert "5 mm" in flair("ReMIND-066").note and "5 mm" in flair("ReMIND-110").note
    assert [l.key for l in rc.descriptor_for("ReMIND-110", "pre").labels] == ["cerebrum", "tumor"]
    assert [m.canonical for m in rc.descriptor_for("ReMIND-110", "intra").modalities][-2:] == ["t2_blade", "t2_blade_cor"]
    assert any("T2" in n for n in rc.descriptor_for("ReMIND-066", "pre").notes)
    with pytest.raises(ValueError):
        rc.parse_case_id("ReMIND-999_pre")
def _write_synthetic_patient(root, name="ReMIND-013"):
    """A tiny oblique 'patient': a bright head sphere, brain sphere, cerebrum/ventricle/tumor/residual masks."""
    d = root / name; d.mkdir(parents=True)
    n = 64
    z, y, x = np.mgrid[:n, :n, :n]
    r = np.sqrt((x - 32) ** 2 + (y - 32) ** 2 + (z - 32) ** 2)
    head = np.where(r < 28, 700.0, 0.0) + np.where(r < 20, 400.0 + 12.0 * (x - 32), 0.0)
    aff = _rot_affine(8, (1, 1, 1), (-32, -32, -32))
    def save(stem, arr, a=aff):
        nib.save(nib.Nifti1Image(arr.astype(np.float32 if arr.dtype != np.uint8 else np.uint8), a), d / f"{stem}.nii.gz")
    for stem in ("preop_T1ce", "preop_T1_MP2RAGE", "preop_T2", "preop_FLAIR", "intraop_T1_MP2RAGE", "intraop_FLAIR", "intraop_T2_BLADE"):
        save(stem, head)
    cer = (r < 18); ven = (np.abs(x - 32) < 3) & (np.abs(y - 32) < 3) & (np.abs(z - 32) < 3)
    tum = (np.abs(x - 40) < 5) & (np.abs(y - 32) < 5) & (np.abs(z - 32) < 5)
    save("preop_seg_cerebrum", cer.astype(np.uint8)); save("preop_seg_ventricles", ven.astype(np.uint8))
    save("preop_seg_tumor", tum.astype(np.uint8))
    res = (np.abs(x - 40) < 3) & (np.abs(y - 32) < 3) & (np.abs(z - 32) < 3)
    save("intraop_seg_tumor_residual", res.astype(np.uint8))
    return tum, res
def test_load_synthetic_case(tmp_path):
    tum, res = _write_synthetic_patient(tmp_path)
    c = remind.load_remind_case("ReMIND-013", "pre", root=tmp_path, margin_mm=5)
    assert np.allclose(c.affine[:3, :3], np.eye(3))
    assert c.brain[c.masks[3]].all() and c.brain[c.masks[2]].all()   # brain contains tumor and ventricles
    assert abs(c.masks[3].sum() - tum.sum()) / tum.sum() < 0.1
    assert (c.seg[c.masks[3]] == 3).all()                              # precedence in the packed byte
    assert c.volumes["t1c"].max() <= 1 and c.volumes["t1c"].min() >= 0
    assert c.volumes["t1c"][c.head & ~c.brain].max() > 0              # outside-brain intensity is kept, not zeroed
    assert c.head.sum() > c.brain.sum()
    ci = remind.load_remind_case("ReMIND-013", "intra", root=tmp_path, margin_mm=5)
    assert set(ci.volumes) == {"t1m", "flair", "t2b"} and ci.brain[ci.masks[1]].all() and ci.head.sum() > 0
def test_export_synthetic(tmp_path, monkeypatch):
    _write_synthetic_patient(tmp_path / "nifti")
    monkeypatch.setattr(rc, "REMIND_ROOT", tmp_path / "nifti")
    out, img = tmp_path / "web", tmp_path / "imaging"
    mb = export_remind_case("ReMIND-013_pre", out_dir=out, imaging_dir=img, root=tmp_path / "nifti")
    assert mb > 0
    text = (out / "ReMIND-013_pre.js").read_text(encoding="utf-8")
    assert text.startswith("window.NP_DATA")
    data = json.loads(text[text.index("]=") + 2:-1])
    assert data["meta"]["lab_format"] == "byte_brain" and "brain" in data and set(data["vols"]) == {"t1c", "t1m", "t2", "flair"}
    assert {"brain", "head", "L1", "L2", "L3"} <= set(data["meshes"]) and data["meshes"]["head"] is not None
    info = json.loads((img / "ReMIND-013_pre.json").read_text(encoding="utf-8"))
    assert info["labels"]["tumor"]["volume_ml"] > 0 and info["brain_shift_corrected"] is False
    assert "header_hemisphere" in info["labels"]["tumor"] and "header_hemisphere" not in info["labels"]["cerebrum"]
    export_remind_case("ReMIND-013_intra", out_dir=out, imaging_dir=img, root=tmp_path / "nifti")
    assert write_case_index(out) == ["ReMIND-013_intra", "ReMIND-013_pre"]
    idx = (out / "cases.js").read_text(encoding="utf-8")
    assert '"timepoint": "intra"' in idx and '"dataset": "remind"' in idx
def test_pack_labels_byte_brain():
    seg = np.array([0, 1, 3], np.uint8); brain = np.array([0, 1, 1])
    lab, br = pack_labels(seg, brain, "byte_brain")
    assert lab.tolist() == [0, 1, 3] and br.tolist() == [0, 1, 1]
@pytest.mark.skipif(not (rc.REMIND_ROOT / "ReMIND-013" / "preop_T1ce.nii.gz").exists(), reason="ReMIND data missing")
def test_real_013_pre():
    c = remind.load_remind_case("ReMIND-013", "pre")
    assert np.allclose(c.affine[:3, :3], np.eye(3)) and all(100 < s < 200 for s in c.brain.shape)
    assert abs(c.masks[3].sum() / 1000 - 35.26) < 0.5
    assert 880 < c.brain.sum() / 1000 < 915
