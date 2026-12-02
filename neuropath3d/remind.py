"""ReMIND loader: resamples the converted NIfTI series of one patient/time point onto a 1 mm isotropic
RAS-aligned grid, builds the brain mask and head mask, and returns a Case for the exporter.
Voxels outside the brain keep their original intensity (not zeroed)."""
from dataclasses import dataclass
import numpy as np, nibabel as nib
from nibabel.processing import resample_from_to
from scipy import ndimage as ndi
from skimage.filters import threshold_otsu
from .case import Case
from .remind_config import (REMIND_ROOT, PATIENTS, PRE_IDS, INTRA_IDS, MARGIN_MM, modality_specs, parse_case_id)
@dataclass
class RemindCase(Case):
    head: np.ndarray = None       # bool scalp/skull mask on the same grid
    masks: dict = None            # label id -> bool original per-structure mask (before packing)
    meta: dict = None             # grid/source info for the imaging JSON
def build_grid(ref_img, spacing=1.0):
    """(shape, affine) of a RAS-diagonal grid with `spacing` mm voxels covering the reference field of view."""
    shape = np.array(ref_img.shape[:3])
    corners = np.array([[i, j, k] for i in (-0.5, shape[0] - 0.5) for j in (-0.5, shape[1] - 0.5) for k in (-0.5, shape[2] - 0.5)])
    world = nib.affines.apply_affine(ref_img.affine, corners)
    lo, hi = world.min(0), world.max(0)
    n = np.maximum(np.ceil((hi - lo) / spacing - 1e-6).astype(int), 1)
    aff = np.diag([spacing, spacing, spacing, 1.0])
    aff[:3, 3] = lo + spacing / 2          # voxel centres
    return tuple(int(x) for x in n), aff
def resample(img, grid, order):
    """Resample a NIfTI image onto grid=(shape, affine). order 1 for images, 0 for masks. Outside the source is 0."""
    out = resample_from_to(img, grid, order=order, mode="constant", cval=0.0)
    return np.asarray(out.dataobj, dtype=np.float32)
def brain_mask(cerebrum, tumor, ventricles=None):
    """cerebrum union tumor union ventricles, then closing (3 iterations) and hole filling."""
    m = np.asarray(cerebrum, bool) | np.asarray(tumor, bool)
    if ventricles is not None:
        m |= np.asarray(ventricles, bool)
    # closing erodes at the array border, so keep the union itself: the tumor is always inside the mask
    return ndi.binary_fill_holes(ndi.binary_closing(m, iterations=3) | m)
def head_mask(vol, sigma=1.5):
    """Scalp/skull surface mask: Gaussian smoothing, Otsu threshold, largest component, hole fill, closing."""
    s = ndi.gaussian_filter(np.asarray(vol, np.float32), sigma)
    if not np.any(s > s.min()):
        return np.zeros(s.shape, bool)
    m = s > threshold_otsu(s)
    lab, n = ndi.label(m)
    if n == 0:
        return m
    if n > 1:
        m = lab == (1 + int(np.argmax(ndi.sum(m, lab, range(1, n + 1)))))
    m = ndi.binary_fill_holes(m)
    m = ndi.binary_closing(m, iterations=2)
    return ndi.binary_fill_holes(m)
def pack_precedence(masks_by_id, order):
    """One byte per voxel. `order` lists label ids from lowest to highest precedence; later ids overwrite earlier ones."""
    shape = next(iter(masks_by_id.values())).shape
    seg = np.zeros(shape, np.uint8)
    for lid in order:
        if lid in masks_by_id:
            seg[masks_by_id[lid] > 0] = lid
    return seg
def crop_slices(mask, margin_mm, spacing=1.0):
    """Bounding box of mask plus margin, clipped to the array."""
    idx = np.argwhere(mask)
    if len(idx) == 0:
        raise ValueError("empty brain mask")
    m = int(np.ceil(margin_mm / spacing))
    lo, hi = np.maximum(idx.min(0) - m, 0), np.minimum(idx.max(0) + m + 1, mask.shape)
    return tuple(slice(int(a), int(b)) for a, b in zip(lo, hi))
def _load_mask(path, grid):
    return resample(nib.load(path), grid, 0) > 0.5
def _preop_masks(patient, root, grid):
    cfg, d = PATIENTS[patient], root / patient
    cer = _load_mask(d / "preop_seg_cerebrum.nii.gz", grid)
    tum = _load_mask(d / cfg["tumor_file"], grid)
    ven = _load_mask(d / "preop_seg_ventricles.nii.gz", grid) if cfg["ventricles"] else None
    return cer, ven, tum
def load_remind_case(patient, timepoint, root=REMIND_ROOT, margin_mm=MARGIN_MM):
    """Load one ReMIND case entry. timepoint is 'pre' or 'intra'. Returns a RemindCase on a cropped 1 mm RAS grid."""
    if patient not in PATIENTS:
        raise ValueError(f"unknown patient {patient!r}")
    d = root / patient
    ref_name = "preop_T1ce" if timepoint == "pre" else "intraop_T1_MP2RAGE"
    ref = nib.load(d / f"{ref_name}.nii.gz")
    grid = build_grid(ref)
    # preop masks always come from the preop grid; intraop carries the preop brain mask over by affine (no registration)
    if timepoint == "pre":
        cer, ven, tum = _preop_masks(patient, root, grid)
        brain = brain_mask(cer, tum, ven)
        masks = {PRE_IDS["cerebrum"]: cer, PRE_IDS["tumor"]: tum}
        if ven is not None:
            masks[PRE_IDS["ventricles"]] = ven
        seg = pack_precedence(masks, [PRE_IDS["cerebrum"], PRE_IDS["ventricles"], PRE_IDS["tumor"]])
    elif timepoint == "intra":
        pre_grid = build_grid(nib.load(d / "preop_T1ce.nii.gz"))
        cer, ven, tum = _preop_masks(patient, root, pre_grid)
        pre_brain = brain_mask(cer, tum, ven)
        pre_img = nib.Nifti1Image(pre_brain.astype(np.uint8), pre_grid[1])
        res = _load_mask(d / "intraop_seg_tumor_residual.nii.gz", grid)
        brain = (resample(pre_img, grid, 0) > 0.5) | res
        # MP2RAGE background is noise, so a threshold cannot find the scalp: carry the preop head mask over instead
        pre_head = head_mask(resample(nib.load(d / "preop_T1ce.nii.gz"), pre_grid, 1))
        head_carried = resample(nib.Nifti1Image(pre_head.astype(np.uint8), pre_grid[1]), grid, 0) > 0.5
        masks = {INTRA_IDS["residual"]: res}
        seg = pack_precedence(masks, [INTRA_IDS["residual"]])
    else:
        raise ValueError(f"unknown timepoint {timepoint!r}")
    raw = {}
    for canon, key, _, stem, _ in modality_specs(patient, timepoint):
        raw[key] = resample(nib.load(d / f"{stem}.nii.gz"), grid, 1)
    head = head_mask(raw["t1c"]) if timepoint == "pre" else head_carried
    sl = crop_slices(brain, margin_mm)
    vols = {}
    for key, v in raw.items():
        # scale with brain-mask p1-p99; voxels outside the brain keep their intensity under the same scaling
        vals = v[brain]
        a, b = np.percentile(vals, [1, 99]) if vals.size else (0.0, 1.0)
        vols[key] = np.clip((v[sl] - a) / max(b - a, 1e-6), 0, 1).astype(np.float32)
    aff = grid[1].copy()
    aff[:3, 3] = aff[:3, 3] + np.array([s.start for s in sl])
    case = RemindCase(
        name=f"{patient}_{timepoint}", affine=aff, spacing=np.array([1.0, 1.0, 1.0]), volumes=vols,
        seg=seg[sl].astype(np.int8), brain=brain[sl], brain_version="remind_union_v1",
        head=head[sl], masks={k: v[sl] for k, v in masks.items()},
        meta=dict(reference=ref_name, full_grid_shape=list(grid[0]), crop_start=[s.start for s in sl], margin_mm=margin_mm))
    return case
