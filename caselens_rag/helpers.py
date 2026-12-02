"""Data helpers for the agent. Numbers come only from the exporter output (data/caselens/imaging/<case>.json,
written by neuropath3d.export_web from the NIfTI files) and from the converted-data label files (seg_labels.json).
Nothing here is estimated from images or by a model.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from . import IMAGING_DIR, NIFTI_DIR

_CASE_RE = re.compile(r"^(ReMIND-\d{3})(?:_(pre|intra))?$")

# Meaning of each label, from the ReMIND paper (doi 10.1038/s41597-024-03295-z, Segmentation data section).
LABEL_MEANING = {
    "tumor": {
        "source_file_key": "preop_seg_tumor",
        "meaning_ko": "수술 전 전체 종양. 신경외과 전임의가 수동 분할하고 담당 교수가 필요 시 보정. 조영 증강 병변은 증강 영역과 괴사 코어를 포함하고, 비증강 병변은 T2/FLAIR 고신호 영역 안의 고형/결절 부분.",
        "creation": "manual, preoperative (surgical planning)",
    },
    "residual": {
        "source_file_key": "intraop_seg_tumor_residual",
        "meaning_ko": "수술 중 MRI(iMRI)에서 보이는 잔존 종양. 수술 전 종양과 같은 정의를 따르며, 수술 후 영상이 아님.",
        "creation": "manual, intraoperative MRI",
    },
    "cerebrum": {
        "source_file_key": "preop_seg_cerebrum",
        "meaning_ko": "대뇌. Brainlab Object Manipulation 모듈로 자동 분할. 논문은 정답(gold standard)으로 쓰지 말고 출발점으로 쓰라고 밝힘.",
        "creation": "automatic (Brainlab), preoperative",
    },
    "ventricles": {
        "source_file_key": "preop_seg_ventricles",
        "meaning_ko": "뇌실. Brainlab Object Manipulation 모듈로 자동 분할. 수술에 필요하다고 판단된 환자에서만 분할됨.",
        "creation": "automatic (Brainlab), preoperative",
    },
}
PAPER = {"doi": "10.1038/s41597-024-03295-z", "level": 2, "source_url": "https://pmc.ncbi.nlm.nih.gov/articles/PMC11093985/"}


def parse_case(case_id: str) -> tuple[str, str | None]:
    m = _CASE_RE.match(case_id) if isinstance(case_id, str) else None
    if not m:
        raise ValueError(f"invalid case id {case_id!r}")
    return m.group(1), m.group(2)


def _imaging_entries(case_id: str, imaging_dir: Path) -> list[dict]:
    patient, tp = parse_case(case_id)
    names = [f"{patient}_{tp}"] if tp else [f"{patient}_pre", f"{patient}_intra"]
    out = []
    for n in names:
        p = imaging_dir / f"{n}.json"
        if not p.is_file():
            raise FileNotFoundError(f"no imaging metadata for {n}")
        out.append(json.loads(p.read_text(encoding="utf-8")))
    return out


def get_tumor_statistics(case_id: str, imaging_dir: Path = IMAGING_DIR) -> dict:
    """Per-label volume, centroid, bounding-box extent and header hemisphere for a case entry
    ('ReMIND-013_pre') or for both time points of a patient ('ReMIND-013')."""
    entries = []
    for d in _imaging_entries(case_id, imaging_dir):
        labels = {}
        for key, v in d["labels"].items():
            labels[key] = {k: v[k] for k in ("name", "volume_ml", "centroid_mm", "bbox_extent_mm", "header_hemisphere", "hemisphere_basis", "elongation") if k in v}
        entries.append({
            "case_id": d["case_id"], "timepoint": d["timepoint"], "grid_spacing_mm": d["spacing_mm"],
            "brain_volume_ml": d.get("brain_volume_ml"), "labels": labels, "notes": d.get("notes", []),
            "brain_shift_corrected": d.get("brain_shift_corrected", False),
        })
    return {
        "patient_id": parse_case(case_id)[0], "entries": entries,
        "source": f"data/caselens/imaging/*.json (exporter output computed from the NIfTI segmentations, 1 mm grid, RAS header coordinates)",
        "coordinate_note": "centroid_mm and bbox_extent_mm are in mm on the exported RAS grid. The hemisphere is by header coordinates only.",
    }


def get_segmentation_labels(case_id: str, imaging_dir: Path = IMAGING_DIR, nifti_dir: Path = NIFTI_DIR) -> dict:
    """Label ids and names used in the viewer, the TCIA label names and native voxel counts from seg_labels.json,
    and the meaning of each segmentation from the ReMIND paper (Level 2)."""
    from neuropath3d.remind_config import PATIENTS

    patient = parse_case(case_id)[0]
    raw = json.loads((nifti_dir / patient / "seg_labels.json").read_text(encoding="utf-8"))
    tumor_file = PATIENTS[patient]["tumor_file"].removesuffix(".nii.gz")
    entries = []
    for d in _imaging_entries(case_id, imaging_dir):
        labels = {}
        for key, v in d["labels"].items():
            meaning = LABEL_MEANING.get(key, {})
            file_key = tumor_file if key == "tumor" else meaning.get("source_file_key")
            src = raw.get(file_key, {})
            labels[key] = {
                "id": v["id"], "name": v["name"], "meaning_ko": meaning.get("meaning_ko"),
                "creation": meaning.get("creation"), "source_file": f"{file_key}.nii.gz" if file_key else None,
                "tcia_label_names": src.get("labels"), "native_voxel_counts": src.get("voxel_counts"),
                "reference_image": src.get("reference_image"),
            }
        entries.append({"case_id": d["case_id"], "timepoint": d["timepoint"], "labels": labels,
                        "notes": [n for n in d.get("notes", []) if "분할" in n or "마스크" in n]})
    return {"patient_id": patient, "entries": entries, "meaning_source": PAPER}
