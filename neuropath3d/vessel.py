"""표준 동맥 확률 Atlas(Mouches & Forkert 2019, CC0)를 웹 뷰어용으로 내보낸다.
입력: data/atlas/vessel_MoucheForkert2019/vesselProbabilities.nii.gz (0.5 mm, MNI, 0~100 %)
출력: neuropath_web/data/vessel.js
 - vp: 1 mm 격자(BraTS, Harvard-Oxford와 같은 격자)로 2x2x2 최댓값 풀링한 확률 uint8
 - levels: 임계값별 3D 표면 메시 (0.5 mm 원본에서 추출)"""
import base64, gzip, json
import numpy as np, nibabel as nib
import pyvista as pv
from scipy import ndimage as ndi
from skimage.measure import marching_cubes
from . import PROJECT_ROOT
from .atlas import to_ras

SRC = PROJECT_ROOT / "data" / "atlas" / "vessel_MoucheForkert2019" / "vesselProbabilities.nii.gz"
WEB = PROJECT_ROOT / "neuropath_web"
LEVELS = [10, 30, 50, 70]          # 임계값(%)
MIN_VOX = 40                       # 0.5 mm 복셀 기준, 이보다 작은 조각은 잡음으로 보고 버림
TARGET_FACES = 60000


def b64gz(a):
    return base64.b64encode(gzip.compress(np.ascontiguousarray(a).tobytes(), 6)).decode()


def level_mesh(prob, origin, thr):
    mask = prob >= thr
    lab, n = ndi.label(mask)
    if n == 0:
        return None
    sizes = ndi.sum(mask, lab, range(1, n + 1))
    keep = np.isin(lab, 1 + np.where(sizes >= MIN_VOX)[0])
    work = np.where(keep, ndi.gaussian_filter(prob, 0.6), 0).astype(np.float32)
    work = np.pad(work, 2)
    v, f, _, _ = marching_cubes(work, level=thr)
    v = (v - 2) * 0.5 + np.asarray(origin)[None]       # 0.5 mm 간격, RAS 배열: 세계 좌표 = origin + 0.5 * index
    m = pv.PolyData(v, np.c_[np.full(len(f), 3), f].ravel()).smooth(n_iter=10, relaxation_factor=0.1)
    if m.n_cells > TARGET_FACES:
        m = m.decimate(1 - TARGET_FACES / m.n_cells)
    return m, int(keep.sum())


def build():
    img = nib.load(SRC)
    prob, aff = to_ras(img)
    prob = prob.astype(np.float32)
    assert np.allclose(np.abs(np.diag(aff)[:3]), 0.5) and (np.diag(aff)[:3] > 0).all(), aff
    origin05 = aff[:3, 3]
    atlas_origin = np.array([-91.0, -126.0, -72.0])   # Harvard-Oxford/BraTS 1 mm 격자의 RAS 원점
    assert np.allclose(origin05, atlas_origin - 0.25), (origin05, "1 mm 격자의 정확한 2배 세분이 아님")
    nx, ny, nz = (s // 2 for s in prob.shape)
    p8 = np.rint(prob).astype(np.uint8)
    vp = p8[: nx * 2, : ny * 2, : nz * 2].reshape(nx, 2, ny, 2, nz, 2).max(axis=(1, 3, 5))
    levels = []
    for t in LEVELS:
        r = level_mesh(prob, origin05, t)
        if r is None:
            continue
        m, nvox = r
        levels.append(dict(t=t, vox05=nvox, ml=round(nvox * 0.125 / 1000, 2),
                           v=b64gz(m.points.astype(np.float32)), f=b64gz(m.faces.reshape(-1, 4)[:, 1:].astype(np.uint32))))
        print(f"{t}%: {nvox} 복셀(0.5 mm), {m.n_cells} 면", flush=True)
    data = dict(dims=[int(nx), int(ny), int(nz)], origin=[float(x) for x in atlas_origin], vp=b64gz(vp), levels=levels,
                source="Mouches & Forkert 2019, Sci Data 6:29, figshare 10.6084/m9.figshare.7026179 (CC0)")
    out = WEB / "data" / "vessel.js"
    out.write_text("window.NP_VESSEL=" + json.dumps(data, ensure_ascii=False) + ";", encoding="utf-8")
    print(f"저장: {out.stat().st_size / 1e6:.1f} MB")


if __name__ == "__main__":
    build()
