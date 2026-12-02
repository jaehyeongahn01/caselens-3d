"""단계 1: 케이스 로딩과 전처리. 모든 공간 계산은 affine을 적용한 세계 좌표(mm)로 한다."""
from dataclasses import dataclass, field, replace
import numpy as np, nibabel as nib
from scipy import ndimage as ndi
from . import BRATS_ROOT

MODALITIES = ["t1c", "t1n", "t2f", "t2w"]
# BraTS 2024 GLI(수술 후 교모세포종) 라벨. 1 NETC, 2 SNFH, 3 ET, 4 RC.
LABELS = {1: "NETC (non-enhancing core)", 2: "SNFH (edema)", 3: "ET (enhancing)", 4: "RC (resection cavity)"}
LABEL_COLORS = {1: "royalblue", 2: "gold", 3: "red", 4: "limegreen"}
# 연구용 라벨 그룹(기획서 v3, 1.2절). RC(절제강)는 종양 조직이 아니므로 TC, WT에 넣지 않는다.
LABEL_GROUPS = {"NETC": (1,), "SNFH": (2,), "ET": (3,), "RC": (4,), "TC": (1, 3), "WT": (1, 2, 3)}
BRAIN_MASK_VERSION = "image_v1"     # 영상에서만 만든 뇌 마스크(분할 마스크와 무관)


@dataclass
class Case:
    name: str
    affine: np.ndarray
    spacing: np.ndarray          # mm, (3,)
    volumes: dict                # 모달리티 -> 정규화된 float32 볼륨
    seg: np.ndarray              # int8 라벨 볼륨
    brain: np.ndarray            # bool 뇌 마스크
    inv_affine: np.ndarray = field(init=False)
    brain_version: str = BRAIN_MASK_VERSION

    def __post_init__(self):
        self.inv_affine = np.linalg.inv(self.affine)

    # 좌표 변환
    def vox2world(self, ijk):
        ijk = np.atleast_2d(ijk).astype(float)
        return (self.affine @ np.c_[ijk, np.ones(len(ijk))].T).T[:, :3]

    def world2vox(self, xyz):
        xyz = np.atleast_2d(xyz).astype(float)
        return (self.inv_affine @ np.c_[xyz, np.ones(len(xyz))].T).T[:, :3]

    def label_mask(self, labels):
        return np.isin(self.seg, list(labels))

    def group_mask(self, group):
        """라벨 그룹 이름(ET, NETC, SNFH, RC, TC, WT)의 bool 마스크."""
        return np.isin(self.seg, LABEL_GROUPS[group])

    def with_seg(self, seg):
        """분할 마스크만 바꾼 새 Case. 영상, 뇌 마스크, affine은 그대로 공유한다(진입점이 마스크에 따라 변하지 않게)."""
        seg = np.asarray(seg)
        if seg.shape != self.seg.shape:
            raise ValueError(f"분할 마스크 크기가 다릅니다: {seg.shape} vs {self.seg.shape}")
        return replace(self, seg=seg.astype(np.int8, copy=False))

    @property
    def tumor_all(self):
        return self.seg > 0


def normalize(vol, mask, lo=1, hi=99):
    """뇌 안쪽 복셀의 백분위로 잘라 0~1로 맞춘다."""
    out = np.zeros_like(vol, dtype=np.float32)
    v = vol[mask]
    if v.size == 0:
        return out
    a, b = np.percentile(v, [lo, hi])
    out[mask] = np.clip((v[...] - a) / max(b - a, 1e-6), 0, 1)
    return out


def make_brain_mask(vols):
    """BraTS는 skull-stripped이므로 영상이 0이 아닌 영역에서 구멍을 메워 뇌 마스크로 쓴다."""
    m = np.zeros(next(iter(vols.values())).shape, bool)
    for v in vols.values():
        m |= v > 0
    m = ndi.binary_closing(m, iterations=2)
    m = ndi.binary_fill_holes(m)
    lab, n = ndi.label(m)
    if n > 1:
        sizes = ndi.sum(m, lab, range(1, n + 1))
        m = lab == (1 + int(np.argmax(sizes)))
    return m


def load_case(name, root=BRATS_ROOT, legacy_brain_from_seg=False):
    """케이스 로딩. 뇌 마스크는 기본적으로 영상에서만 만든다(brain_version == image_v1).
    legacy_brain_from_seg=True는 Phase 1 초기 동작(정답 분할을 뇌 마스크에 합침)을 재현할 때만 쓴다."""
    d = root / name
    raw, aff = {}, None
    for m in MODALITIES:
        im = nib.load(d / f"{name}-{m}.nii.gz")
        raw[m] = np.asarray(im.dataobj, dtype=np.float32)
        aff = im.affine if aff is None else aff
    seg_im = nib.load(d / f"{name}-seg.nii.gz")
    seg = np.rint(np.asarray(seg_im.dataobj)).astype(np.int8)
    if not np.allclose(seg_im.affine, aff):
        raise ValueError(f"{name}: seg와 영상의 affine이 다릅니다")
    brain = make_brain_mask(raw)
    version = BRAIN_MASK_VERSION
    if legacy_brain_from_seg:
        brain |= seg > 0
        version = "legacy_seg_union"
    vols = {m: normalize(v, brain) for m, v in raw.items()}
    spacing = np.sqrt((aff[:3, :3] ** 2).sum(0))
    return Case(name, aff, spacing, vols, seg, brain, brain_version=version)
