"""웹 뷰어용 데이터 내보내기: neuropath_web/data/<케이스>.js 와 cases.js 를 만든다.
케이스마다 바로 저장하므로 중간에 끊어도 끝낸 케이스는 남는다.
사용: python -m neuropath3d.export_web [케이스...]   (생략하면 데모 5건)"""
import base64, gzip, json, sys
import numpy as np
from . import PROJECT_ROOT
from .case import load_case
from .descriptor import BRATS
from .mesh import mask_to_mesh, tumor_stats
from .viewer import to_ras
from .run_demo import DEMO_CASES
from .remind import load_remind_case
from .remind_config import parse_case_id, descriptor_for, HEAD_FACES

WEB = PROJECT_ROOT / "neuropath_web"
DATA_PREFIX = "window.NP_DATA=window.NP_DATA||{};window.NP_DATA["


def b64gz(a: np.ndarray) -> str:
    return base64.b64encode(gzip.compress(np.ascontiguousarray(a).tobytes(), 6)).decode()


def mesh_payload(m, target_faces):
    if m is None:
        return None
    if m.n_cells > target_faces:
        m = m.decimate(1 - target_faces / m.n_cells)
    f = m.faces.reshape(-1, 4)[:, 1:].astype(np.uint32)
    return dict(v=b64gz(m.points.astype(np.float32)), f=b64gz(f), nv=int(m.n_points), nf=int(len(f)))


def pack_labels(seg, brain, lab_format):
    """Pack a label array and brain mask. packed3: low 3 bits label, bit 3 brain, returns (lab, None).
    byte_brain: one byte label id per voxel plus a separate 0/1 brain array, returns (lab, brain)."""
    seg, brain = seg.astype(np.uint8), (brain > 0).astype(np.uint8)
    if lab_format == "packed3":
        return (seg & 7) | (brain << 3), None
    if lab_format == "byte_brain":
        return seg, brain
    raise ValueError(f"unknown lab_format {lab_format!r}")
def case_entry(path):
    """(name, meta dict) of an exported case file, or None for atlas/vessel/other data files.
    Files without meta (the original BraTS exports) get the BRATS descriptor."""
    head = path.read_text(encoding="utf-8")
    if not head.startswith(DATA_PREFIX):
        return None
    name = path.stem
    i = head.find('"meta": ')
    if i >= 0:
        meta, _ = json.JSONDecoder().raw_decode(head, i + len('"meta": '))
    else:
        meta = BRATS.for_case(name, title=name).to_dict()
    return name, meta
def write_case_index(out_dir):
    entries = {}
    for p in sorted(out_dir.glob("*.js")):
        e = case_entry(p)
        if e:
            m = e[1]
            entries[e[0]] = {k: m.get(k) for k in ("dataset", "patient_id", "timepoint", "title")}
    (out_dir / "cases.js").write_text("window.NP_CASES=%s;window.NP_CASE_INDEX=%s;" % (
        json.dumps(sorted(entries)), json.dumps(entries, ensure_ascii=False)))
    return sorted(entries)
def export_case(name, descriptor=BRATS, out_dir=WEB / "data", legacy_brain_from_seg=False):
    desc = descriptor.for_case(name, title=name) if descriptor.case_id is None else descriptor
    desc.validate()
    case = load_case(name, legacy_brain_from_seg=legacy_brain_from_seg)
    brain_r, aff = to_ras(case, case.brain.astype(np.uint8))
    assert np.allclose(aff[:3, :3], np.diag(np.diag(aff[:3, :3]))) and (np.diag(aff)[:3] > 0).all(), "RAS 정렬 실패"
    seg_r, _ = to_ras(case, case.seg.astype(np.uint8))
    lab, brain_arr = pack_labels(seg_r, brain_r, desc.lab_format)   # packed3: 하위 3비트 라벨, 비트3 = 뇌 마스크
    idx = np.argwhere(brain_r > 0)
    lo, hi = np.maximum(idx.min(0) - 3, 0), np.minimum(idx.max(0) + 4, brain_r.shape)
    sl = tuple(slice(a, b) for a, b in zip(lo, hi))
    spacing = np.diag(aff)[:3]
    origin = aff[:3, 3] + lo * spacing
    vols = {}
    for mod in desc.modalities:
        m = mod.key
        v, _ = to_ras(case, case.volumes[m])
        vols[m] = b64gz(np.rint(v[sl] * 255).astype(np.uint8))
    meshes = {"brain": mesh_payload(mask_to_mesh(case, case.brain, 1.5, 30), 40000)}
    for lb in desc.labels:
        meshes[f"L{lb.id}"] = mesh_payload(mask_to_mesh(case, case.seg == lb.id), 30000)
    stats = {str(lb.id): tumor_stats(case, case.seg == lb.id) for lb in desc.labels}
    data = dict(name=name, meta=desc.to_dict(), dims=[int(x) for x in (hi - lo)], origin=[float(x) for x in origin],
                spacing=[float(x) for x in spacing], lab=b64gz(lab[sl]), vols=vols, meshes=meshes,
                stats=json.loads(json.dumps(stats, default=float)))
    if brain_arr is not None:
        data["brain"] = b64gz(brain_arr[sl])
    out_dir.mkdir(parents=True, exist_ok=True)
    out = out_dir / f"{name}.js"
    out.write_text(DATA_PREFIX + "%s]=%s;" % (json.dumps(name), json.dumps(data, ensure_ascii=False)), encoding="utf-8")
    return out.stat().st_size / 1e6


def imaging_summary(case, desc):
    """Per-label facts computed from the original per-structure masks (written next to the web export)."""
    labels = {}
    bc = case.vox2world(np.argwhere(case.brain)).mean(0)
    for lb in desc.labels:
        st = tumor_stats(case, case.masks[lb.id]) if lb.id in case.masks else dict(volume_ml=0.0)
        st = json.loads(json.dumps(st, default=float))
        if st.get("centroid_mm") and lb.role in ("tumor", "residual", "cavity", "edema"):
            # RAS+: +x is patient right. Basis is the centroid versus the brain-mask centroid, not an anatomical midline.
            st["header_hemisphere"] = "right" if st["centroid_mm"][0] > bc[0] else "left"
            st["hemisphere_basis"] = "centroid x vs brain-mask centroid x (RAS header)"
        labels[lb.key] = dict(id=lb.id, name=lb.name, **st)
    return dict(case_id=desc.case_id, patient_id=desc.patient_id, timepoint=desc.timepoint, dataset=desc.dataset,
                grid_dims=[int(x) for x in case.brain.shape], spacing_mm=[1.0, 1.0, 1.0],
                origin_mm=[float(x) for x in case.affine[:3, 3]], brain_volume_ml=round(float(case.brain.sum()) / 1000, 2),
                head_volume_ml=round(float(case.head.sum()) / 1000, 2),
                modalities=[dict(key=m.key, canonical=m.canonical, label=m.label, note=m.note) for m in desc.modalities],
                labels=labels, notes=desc.notes, brain_shift_corrected=False, source=case.meta)
def export_remind_case(cid, out_dir=WEB / "data", imaging_dir=PROJECT_ROOT / "data" / "caselens" / "imaging", root=None):
    """Export one ReMIND entry (e.g. ReMIND-013_pre) as byte_brain data. Returns the file size in MB."""
    patient, tp = parse_case_id(cid)
    desc = descriptor_for(patient, tp)
    case = load_remind_case(patient, tp, **({"root": root} if root else {}))
    assert np.allclose(case.affine[:3, :3], np.eye(3)), "RAS 정렬 실패"
    lab, brain_arr = pack_labels(case.seg, case.brain, "byte_brain")
    vols = {m.key: b64gz(np.rint(case.volumes[m.key] * 255).astype(np.uint8)) for m in desc.modalities}
    meshes = {"brain": mesh_payload(mask_to_mesh(case, case.brain, 1.5, 30), 40000),
              "head": mesh_payload(mask_to_mesh(case, case.head, 1.0, 10), HEAD_FACES)}
    for lb in desc.labels:
        meshes[f"L{lb.id}"] = mesh_payload(mask_to_mesh(case, case.masks[lb.id]), 30000)
    stats = {str(lb.id): tumor_stats(case, case.masks[lb.id]) for lb in desc.labels}
    data = dict(name=cid, meta=desc.to_dict(), dims=[int(x) for x in case.brain.shape],
                origin=[float(x) for x in case.affine[:3, 3]], spacing=[1.0, 1.0, 1.0], lab=b64gz(lab), brain=b64gz(brain_arr),
                vols=vols, meshes=meshes, stats=json.loads(json.dumps(stats, default=float)))
    out_dir.mkdir(parents=True, exist_ok=True)
    out = out_dir / f"{cid}.js"
    out.write_text(DATA_PREFIX + "%s]=%s;" % (json.dumps(cid), json.dumps(data, ensure_ascii=False)), encoding="utf-8")
    imaging_dir.mkdir(parents=True, exist_ok=True)
    (imaging_dir / f"{cid}.json").write_text(json.dumps(imaging_summary(case, desc), ensure_ascii=False, indent=1), encoding="utf-8")
    return out.stat().st_size / 1e6
def main(cases=None, dataset="brats"):
    for name in cases or ([] if dataset == "remind" else DEMO_CASES):
        mb = export_remind_case(name) if dataset == "remind" else export_case(name)
        print(f"{name}: {mb:.1f} MB", flush=True)
        write_case_index(WEB / "data")
if __name__ == "__main__":
    args = sys.argv[1:]
    ds = "brats"
    if "--dataset" in args:
        i = args.index("--dataset"); ds = args[i + 1]; args = args[:i] + args[i + 2:]
    main(args or None, ds)
