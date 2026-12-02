"""ReMIND per-patient file map and modality offer (inspection report sections 3 and 6(d)).
Preop and intraop are separate case entries. Intraop entries have no T1ce."""
from . import PROJECT_ROOT
from .descriptor import Descriptor, Label, Modality
REMIND_ROOT = PROJECT_ROOT / "data" / "ReMIND" / "nifti"
FLAIR_2D_NOTE = "2D 5 mm, z 해상도 낮음"
BRAIN_SHIFT_NOTE = "수술 전/중 영상은 헤더(affine) 기준으로만 맞춘 것이며 brain shift는 보정되지 않았습니다."
DEFACE_NOTE = "원본 영상에서 얼굴 부위는 제거(defacing)되어 있어 두피/두개골 표면의 앞쪽이 잘려 보일 수 있어요."
MARGIN_MM = 15
HEAD_FACES = 40000
# label ids per time point. The preop byte uses precedence tumor > ventricles > cerebrum.
PRE_IDS = {"cerebrum": 1, "ventricles": 2, "tumor": 3}
INTRA_IDS = {"residual": 1}
# canonical name -> (storage key, label, file stem). The 066/110 FLAIR carries a low z-resolution note.
_T1 = ("t1m", "T1 (MP2RAGE)")     # not claimed to be pre-contrast
PATIENTS = {
    "ReMIND-013": dict(
        tumor_file="preop_seg_tumor.nii.gz", ventricles=True, tumor_note=None,
        pre=[("t1ce", "t1c", "T1ce", "preop_T1ce", None), ("t1", *_T1, "preop_T1_MP2RAGE", None),
             ("t2", "t2", "T2 (SPACE)", "preop_T2", None), ("flair", "flair", "FLAIR", "preop_FLAIR", None)],
        intra=[("t1", *_T1, "intraop_T1_MP2RAGE", None), ("flair", "flair", "FLAIR", "intraop_FLAIR", None),
               ("t2_blade", "t2b", "T2 BLADE", "intraop_T2_BLADE", "2D, 2 mm")]),
    "ReMIND-066": dict(
        tumor_file="preop_seg_tumor_T2ref.nii.gz", ventricles=True,
        tumor_note="종양 분할은 T2 기준 마스크(56.4 mL)를 썼어요. MP2RAGE 기준 마스크는 55.96 mL로 두 마스크의 Dice가 약 0.66이에요.",
        pre=[("t1ce", "t1c", "T1ce", "preop_T1ce", None), ("t1", *_T1, "preop_T1_MP2RAGE", None),
             ("t2", "t2", "T2 (SPACE)", "preop_T2", None), ("flair", "flair", "FLAIR", "preop_FLAIR", FLAIR_2D_NOTE)],
        intra=[("t1", *_T1, "intraop_T1_MP2RAGE", None), ("flair", "flair", "FLAIR", "intraop_FLAIR", None),
               ("t2_blade", "t2b", "T2 BLADE", "intraop_T2_BLADE", "2D, 2 mm")]),
    "ReMIND-110": dict(
        tumor_file="preop_seg_tumor.nii.gz", ventricles=False, tumor_note=None,
        pre=[("t1ce", "t1c", "T1ce", "preop_T1ce", None), ("t1", *_T1, "preop_T1_MP2RAGE", None),
             ("t2", "t2", "T2 (SPACE)", "preop_T2", None), ("flair", "flair", "FLAIR", "preop_FLAIR", FLAIR_2D_NOTE)],
        intra=[("t1", *_T1, "intraop_T1_MP2RAGE", None), ("flair", "flair", "FLAIR", "intraop_FLAIR", None),
               ("t2_blade", "t2b", "T2 BLADE (축상)", "intraop_T2_BLADE", "2D, 2 mm"),
               ("t2_blade_cor", "t2bc", "T2 BLADE (관상)", "intraop_T2_BLADE_COR", "2D, 3 mm")]),
}
def case_id(patient, timepoint):
    return f"{patient}_{timepoint}"
def parse_case_id(cid):
    patient, _, tp = cid.rpartition("_")
    if patient not in PATIENTS or tp not in ("pre", "intra"):
        raise ValueError(f"unknown ReMIND case id {cid!r}")
    return patient, tp
def modality_specs(patient, timepoint):
    """[(canonical, key, label, file stem, note)]"""
    return list(PATIENTS[patient]["pre" if timepoint == "pre" else "intra"])
def descriptor_for(patient, timepoint):
    cfg = PATIENTS[patient]
    mods = [Modality(key, canon, label, note) for canon, key, label, _, note in modality_specs(patient, timepoint)]
    sibs = [case_id(patient, "pre"), case_id(patient, "intra")]
    if timepoint == "pre":
        labels = [Label(PRE_IDS["cerebrum"], "cerebrum", "대뇌", "#b0b0b0", 0.12, "structure")]
        if cfg["ventricles"]:
            labels.append(Label(PRE_IDS["ventricles"], "ventricles", "뇌실", "#3399ff", 0.5, "structure"))
        labels.append(Label(PRE_IDS["tumor"], "tumor", "종양", "#ff3b30", 0.9, "tumor"))
        focus, default = {"all": ["tumor"]}, "t1ce"
        title = f"{patient} 수술 전 (pre)"
        notes = [BRAIN_SHIFT_NOTE, DEFACE_NOTE] + ([cfg["tumor_note"]] if cfg["tumor_note"] else [])
    else:
        labels = [Label(INTRA_IDS["residual"], "residual", "잔존 종양", "#ff9f0a", 0.9, "residual")]
        focus, default = {"all": ["residual"]}, "t1"
        title = f"{patient} 수술 중 (intra)"
        notes = [BRAIN_SHIFT_NOTE, "수술 중 영상에는 T1ce가 없어요. 잔존 종양 마스크는 수술 중 영상 기준이에요.",
                 "수술 중 두피 표면은 수술 중 영상이 아니라 수술 전 T1ce에서 만든 표면을 헤더 기준으로 옮긴 것이에요(수술 중 MP2RAGE는 배경 잡음 때문에 임계값으로 분리되지 않았어요).", DEFACE_NOTE]
    desc = Descriptor(
        dataset="remind", modalities=mods, labels=labels, default_modality=default,
        focus={"default": "all", "groups": focus},
        features={"atlas": False, "vessel": False, "paths": False, "head": True},
        lab_format="byte_brain", case_id=case_id(patient, timepoint), patient_id=patient, timepoint=timepoint,
        title=title, notes=notes, siblings=sibs, brain_shift_corrected=False)
    return desc.validate()
