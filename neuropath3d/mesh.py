"""단계 2: Marching Cubes 표면 메시와 종양 통계 (세계 좌표 mm)."""
import numpy as np
import pyvista as pv
from scipy import ndimage as ndi
from skimage.measure import marching_cubes, mesh_surface_area
from .case import Case


def mask_to_mesh(case: Case, mask, smooth_sigma=0.8, n_smooth=15):
    """bool 마스크 -> pyvista PolyData(세계 좌표). 비어 있으면 None."""
    if mask.sum() < 8:
        return None
    pad = np.pad(mask, 2).astype(np.float32)
    if smooth_sigma:
        pad = ndi.gaussian_filter(pad, smooth_sigma)
    verts, faces, _, _ = marching_cubes(pad, level=0.5)
    verts = verts - 2                       # 패딩 보정 (복셀 좌표)
    world = case.vox2world(verts)
    if np.linalg.det(case.affine[:3, :3]) < 0:   # LAS 등: 면 방향 뒤집기
        faces = faces[:, ::-1]
    f = np.c_[np.full(len(faces), 3), faces].ravel()
    m = pv.PolyData(world, f)
    if n_smooth:
        m = m.smooth(n_iter=n_smooth, relaxation_factor=0.1)
    return m.compute_normals(auto_orient_normals=False, inplace=False)


def tumor_stats(case: Case, mask):
    """부피(mL), 표면적(mm^2), 중심(mm), 바운딩 박스, 길이 축 정보."""
    vox = float(np.prod(case.spacing))
    n = int(mask.sum())
    if n == 0:
        return dict(volume_ml=0.0, surface_mm2=0.0)
    idx = np.argwhere(mask)
    w = case.vox2world(idx)
    # 표면적은 평활화 없는 메시에서 계산
    pad = np.pad(mask, 1).astype(np.float32)
    v, f, _, _ = marching_cubes(pad, level=0.5, spacing=tuple(case.spacing))
    area = float(mesh_surface_area(v, f))
    ev = np.linalg.eigvalsh(np.cov(w.T)) if n > 3 else np.zeros(3)
    ext = w.max(0) - w.min(0)
    return dict(volume_ml=round(n * vox / 1000, 2), surface_mm2=round(area, 1),
                centroid_mm=tuple(np.round(w.mean(0), 1)),
                bbox_extent_mm=tuple(np.round(ext, 1)),
                elongation=round(float(np.sqrt(ev[-1] / max(ev[0], 1e-9))), 2))
