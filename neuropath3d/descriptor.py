"""Dataset descriptor: label, modality and feature definitions shared by the exporter and the web viewer.
The JSON form is stored as `meta` inside NP_DATA[name] (see plan interface I1). BraTS cases carry no meta in
their exported files; the viewer falls back to a built-in copy of BRATS."""
from dataclasses import dataclass, field, asdict, replace
import json
from .case import LABELS, LABEL_GROUPS, MODALITIES

SCHEMA_VERSION = 1
ROLES = ("tumor", "edema", "cavity", "structure", "residual")
LAB_FORMATS = ("packed3", "byte_brain")
DATASETS = ("brats", "remind")
TIMEPOINTS = (None, "pre", "intra")
MAX_LABEL_ID = {"packed3": 7, "byte_brain": 254}   # packed3 keeps the label in the low 3 bits (bit 3 = brain)

@dataclass
class Modality:
    key: str                  # storage key in NP_DATA[name].vols
    canonical: str            # name the agent uses
    label: str
    note: str = None

@dataclass
class Label:
    id: int
    key: str
    name: str
    color: str                # "#rrggbb"
    opacity: float
    role: str

@dataclass
class Descriptor:
    dataset: str
    modalities: list
    labels: list
    default_modality: str
    focus: dict
    features: dict
    lab_format: str = "packed3"
    case_id: str = None
    patient_id: str = None
    timepoint: str = None
    title: str = ""
    notes: list = field(default_factory=list)
    siblings: list = field(default_factory=list)
    brain_shift_corrected: bool = False
    schema_version: int = SCHEMA_VERSION

    def to_dict(self):
        return asdict(self)

    def to_json(self):
        return json.dumps(self.to_dict(), ensure_ascii=False)

    @classmethod
    def from_dict(cls, d):
        d = dict(d)
        d["modalities"] = [Modality(**m) for m in d["modalities"]]
        d["labels"] = [Label(**l) for l in d["labels"]]
        out = cls(**d)
        out.validate()
        return out

    @classmethod
    def from_json(cls, s):
        return cls.from_dict(json.loads(s))

    def for_case(self, case_id, patient_id=None, timepoint=None, title=None, notes=None, siblings=None):
        return replace(self, case_id=case_id, patient_id=patient_id or case_id, timepoint=timepoint,
                       title=title or case_id, notes=list(notes if notes is not None else self.notes),
                       siblings=list(siblings if siblings is not None else [case_id]))

    def label_by_key(self, key):
        return next(l for l in self.labels if l.key == key)

    def validate(self):
        if self.schema_version != SCHEMA_VERSION:
            raise ValueError(f"unsupported schema_version {self.schema_version}")
        if self.dataset not in DATASETS:
            raise ValueError(f"unknown dataset {self.dataset!r}")
        if self.lab_format not in LAB_FORMATS:
            raise ValueError(f"unknown lab_format {self.lab_format!r}")
        if self.timepoint not in TIMEPOINTS:
            raise ValueError(f"unknown timepoint {self.timepoint!r}")
        if not self.labels:
            raise ValueError("descriptor needs at least one label")
        ids, keys = set(), set()
        for l in self.labels:
            if l.role not in ROLES:
                raise ValueError(f"unknown label role {l.role!r}")
            if not 1 <= l.id <= MAX_LABEL_ID[self.lab_format]:
                raise ValueError(f"label id {l.id} out of range for {self.lab_format}")
            if l.id in ids:
                raise ValueError(f"duplicate label id {l.id}")
            if l.key in keys:
                raise ValueError(f"duplicate label key {l.key!r}")
            if not (isinstance(l.color, str) and len(l.color) == 7 and l.color[0] == "#"):
                raise ValueError(f"label color must be #rrggbb: {l.color!r}")
            if not 0 < l.opacity <= 1:
                raise ValueError(f"label opacity out of range: {l.opacity}")
            ids.add(l.id); keys.add(l.key)
        mkeys, canon = set(), set()
        for m in self.modalities:
            if m.key in mkeys or m.canonical in canon:
                raise ValueError(f"duplicate modality {m.key!r}/{m.canonical!r}")
            mkeys.add(m.key); canon.add(m.canonical)
        if self.default_modality not in canon:
            raise ValueError(f"default_modality {self.default_modality!r} is not a modality")
        groups = self.focus.get("groups", {})
        if self.focus.get("default") not in groups:
            raise ValueError("focus.default must name a focus group")
        for g, ks in groups.items():
            for k in ks:
                if k not in keys:
                    raise ValueError(f"focus group {g!r} references unknown label key {k!r}")
        for f in ("atlas", "vessel", "paths", "head"):
            if f not in self.features:
                raise ValueError(f"features.{f} missing")
        return self

# BraTS 2024 GLI. Label names/colors/opacities mirror case.LABELS, the web viewer constants and viewer.LABEL_OPACITY.
_BRATS_LABELS = [
    Label(1, "netc", "NETC", "#4169e1", 0.9, "tumor"),
    Label(2, "snfh", "SNFH(부종)", "#ffd700", 0.25, "edema"),
    Label(3, "et", "ET", "#ff2a2a", 0.95, "tumor"),
    Label(4, "rc", "RC(절제강)", "#32cd32", 0.5, "cavity"),
]
_BRATS_MODS = [Modality("t1c", "t1ce", "T1ce"), Modality("t1n", "t1", "T1"),
               Modality("t2f", "flair", "FLAIR"), Modality("t2w", "t2", "T2")]
BRATS = Descriptor(
    dataset="brats", modalities=_BRATS_MODS, labels=_BRATS_LABELS, default_modality="t1ce",
    focus={"default": "core", "groups": {"core": ["netc", "et"], "all": ["netc", "snfh", "et", "rc"],
                                         "et": ["et"], "edema": ["snfh"]}},
    features={"atlas": True, "vessel": True, "paths": True, "head": False},
    lab_format="packed3", title="BraTS 2024 GLI",
    notes=["BraTS 2024 GLI에는 절제강(라벨 4)이 있는 수술 후 영상이 많아요."])
BRATS.validate()
DESCRIPTORS = {"brats": BRATS}

def label_groups(desc):
    """Label id tuples per focus group, e.g. {"core": (1, 3)}."""
    return {g: tuple(desc.label_by_key(k).id for k in ks) for g, ks in desc.focus["groups"].items()}
