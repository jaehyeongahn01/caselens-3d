"""Harvard-Oxford Atlas(FSL, maxprob thr25, 1 mm)를 웹 뷰어용 데이터로 내보낸다.
출력: neuropath_web/data/atlas.js (구조 메타, 라벨 볼륨 2개, 구조별 3D 메시).
Atlas는 케이스와 무관하므로 한 번만 만든다. BraTS와 격자가 같은지 확인한 뒤 RAS 순서로 맞춘다."""
import base64, gzip, json, re
import numpy as np, nibabel as nib
import pyvista as pv
from nibabel.orientations import io_orientation, apply_orientation, ornt_transform, axcodes2ornt, inv_ornt_aff
from scipy import ndimage as ndi
from skimage.measure import marching_cubes
from . import PROJECT_ROOT, BRATS_ROOT

ATLAS_DIR = PROJECT_ROOT / "data" / "atlas" / "HarvardOxford"
WEB = PROJECT_ROOT / "neuropath_web"

# (영문 키워드, 한글). 위에서부터 처음 맞는 항목을 쓴다.
KO = [
    ("Frontal Pole", "전두극"), ("Insular Cortex", "뇌섬엽"), ("Superior Frontal Gyrus", "상전두이랑"),
    ("Middle Frontal Gyrus", "중전두이랑"), ("pars triangularis", "하전두이랑 삼각부"), ("pars opercularis", "하전두이랑 덮개부"),
    ("Precentral Gyrus", "중심전이랑"), ("Temporal Pole", "측두극"),
    ("Superior Temporal Gyrus, anterior", "상측두이랑 앞부분"), ("Superior Temporal Gyrus, posterior", "상측두이랑 뒷부분"),
    ("Middle Temporal Gyrus, anterior", "중측두이랑 앞부분"), ("Middle Temporal Gyrus, posterior", "중측두이랑 뒷부분"),
    ("Middle Temporal Gyrus, temporooccipital", "중측두이랑 측두후두부"),
    ("Inferior Temporal Gyrus, anterior", "하측두이랑 앞부분"), ("Inferior Temporal Gyrus, posterior", "하측두이랑 뒷부분"),
    ("Inferior Temporal Gyrus, temporooccipital", "하측두이랑 측두후두부"),
    ("Postcentral Gyrus", "중심후이랑"), ("Superior Parietal Lobule", "상두정소엽"),
    ("Supramarginal Gyrus, anterior", "모서리위이랑 앞부분"), ("Supramarginal Gyrus, posterior", "모서리위이랑 뒷부분"),
    ("Angular Gyrus", "각이랑"), ("Lateral Occipital Cortex, superior", "외측후두피질 위부분"),
    ("Lateral Occipital Cortex, inferior", "외측후두피질 아래부분"), ("Intracalcarine", "새발톱 안쪽 피질"),
    ("Frontal Medial Cortex", "내측전두피질"), ("Juxtapositional Lobule", "보조운동 영역 부근(SMA)"),
    ("Subcallosal Cortex", "뇌량밑 피질"), ("Paracingulate Gyrus", "대상옆이랑"),
    ("Cingulate Gyrus, anterior", "대상이랑 앞부분"), ("Cingulate Gyrus, posterior", "대상이랑 뒷부분"),
    ("Precuneous Cortex", "쐐기앞소엽"), ("Cuneal Cortex", "쐐기엽"), ("Frontal Orbital Cortex", "안와전두피질"),
    ("Parahippocampal Gyrus, anterior", "해마옆이랑 앞부분"), ("Parahippocampal Gyrus, posterior", "해마옆이랑 뒷부분"),
    ("Lingual Gyrus", "혀이랑"), ("Temporal Fusiform Cortex, anterior", "방추 피질 앞부분"),
    ("Temporal Fusiform Cortex, posterior", "방추 피질 뒷부분"), ("Temporal Occipital Fusiform", "측두후두 방추 피질"),
    ("Occipital Fusiform", "후두 방추이랑"), ("Frontal Operculum", "전두덮개 피질"), ("Central Opercular", "중심덮개 피질"),
    ("Parietal Operculum", "두정덮개 피질"), ("Planum Polare", "극평면"), ("Heschl", "헤슈이랑(1차 청각 부근)"),
    ("Planum Temporale", "측두평면"), ("Supracalcarine", "새발톱 위쪽 피질"), ("Occipital Pole", "후두극"),
    ("Lateral Ventri", "측뇌실"), ("Thalamus", "시상"), ("Caudate", "미상핵"), ("Putamen", "피각"),
    ("Pallidum", "창백핵"), ("Brain-Stem", "뇌줄기"), ("Hippocampus", "해마"), ("Amygdala", "편도체"), ("Accumbens", "측좌핵"),
]
GROUPS = {   # 해부학적 위치 묶음이며 기능 지도가 아니다
    "motor": ("운동·감각 피질 위치", "#ff9f43", ["Precentral Gyrus", "Postcentral Gyrus"]),
    "language": ("언어 관련 영역 위치", "#ff6bd6", ["pars triangularis", "pars opercularis", "Superior Temporal Gyrus, posterior",
                 "Planum Temporale", "Supramarginal Gyrus", "Angular Gyrus"]),
    "visual": ("시각 관련 영역 위치", "#54a0ff", ["Intracalcarine", "Supracalcarine", "Cuneal", "Lingual", "Occipital Pole", "Lateral Occipital"]),
    "auditory": ("청각 관련 영역 위치", "#feca57", ["Heschl", "Planum Polare"]),
    "deep": ("기저핵·시상", "#1dd1a1", ["Thalamus", "Caudate", "Putamen", "Pallidum", "Accumbens"]),
    "limbic": ("해마·편도체·변연계", "#a29bfe", ["Hippocampus", "Amygdala", "Parahippocampal", "Cingulate", "Paracingulate", "Subcallosal"]),
    "ventricle": ("뇌실", "#74b9ff", ["Lateral Ventri"]),
    "stem": ("뇌줄기", "#b2bec3", ["Brain-Stem"]),
    "other": ("기타 피질", "#8395a7", []),
}
EXCLUDE_SUB = ("White Matter", "Cerebral Cortex")     # 너무 커서 다른 구조를 가림


def ko_name(name):
    for k, v in KO:
        if k.lower() in name.lower():
            return v
    return ""


def group_of(name):
    for g, (_, _, keys) in GROUPS.items():
        if any(k.lower() in name.lower() for k in keys):
            return g
    return "other"


def b64gz(a):
    return base64.b64encode(gzip.compress(np.ascontiguousarray(a).tobytes(), 6)).decode()


def read_labels(xml):
    t = open(ATLAS_DIR / xml, encoding="latin-1").read()
    return [(int(i) + 1, n.strip()) for i, n in re.findall(r'<label index="(\d+)"[^>]*>([^<]*)</label>', t)]


def to_ras(img):
    arr = np.asarray(img.dataobj)
    tr = ornt_transform(io_orientation(img.affine), axcodes2ornt(("R", "A", "S")))
    return np.ascontiguousarray(apply_orientation(arr, tr)), img.affine @ inv_ornt_aff(tr, arr.shape)


def region_mesh(mask, origin, target_faces):
    pad = ndi.gaussian_filter(np.pad(mask, 2).astype(np.float32), 0.8)
    if pad.max() < 0.5:
        return None
    v, f, _, _ = marching_cubes(pad, level=0.5)
    v = v - 2 + np.asarray(origin)[None]          # RAS 배열: 세계 좌표 = origin + index (간격 1 mm)
    m = pv.PolyData(v, np.c_[np.full(len(f), 3), f].ravel()).smooth(n_iter=12, relaxation_factor=0.1)
    if m.n_cells > target_faces:
        m = m.decimate(1 - target_faces / m.n_cells)
    return m


def build():
    cort_img = nib.load(ATLAS_DIR / "HarvardOxford-cortl-maxprob-thr25-1mm.nii.gz")
    sub_img = nib.load(ATLAS_DIR / "HarvardOxford-sub-maxprob-thr25-1mm.nii.gz")
    ref = next(BRATS_ROOT.iterdir())
    bt = nib.load(ref / f"{ref.name}-t1n.nii.gz")
    same_grid = (bt.shape == cort_img.shape and np.allclose(bt.affine, cort_img.affine) and np.allclose(bt.affine, sub_img.affine))
    print("BraTS와 Atlas 격자 동일:", same_grid)
    if not same_grid:
        raise SystemExit("격자가 달라 재표본화가 필요해요")
    cort, aff = to_ras(cort_img)
    sub, _ = to_ras(sub_img)
    assert np.allclose(aff[:3, :3], np.eye(3)), aff
    origin = aff[:3, 3]
    structs, meshes = [], {}
    for vol, arr, labels in (("c", cort, read_labels("HarvardOxford-Cortical-Lateralized.xml")),
                             ("s", sub, read_labels("HarvardOxford-Subcortical.xml"))):
        for val, name in labels:
            if vol == "s" and any(x in name for x in EXCLUDE_SUB):
                continue
            mask = arr == val
            n = int(mask.sum())
            if n == 0:
                continue
            name = name.replace("Ventrical", "Ventricle")
            sid = len(structs)
            side = "L" if name.startswith("Left") else "R" if name.startswith("Right") else ""
            m = region_mesh(mask, origin, 2500)
            structs.append(dict(id=sid, vol=vol, val=int(val), name=name, ko=ko_name(name), side=side,
                                group=group_of(name), voxels=n))
            meshes[str(sid)] = None if m is None else dict(
                v=b64gz(m.points.astype(np.float32)), f=b64gz(m.faces.reshape(-1, 4)[:, 1:].astype(np.uint32)))
    data = dict(dims=list(cort.shape), origin=[float(x) for x in origin], structs=structs,
                groups={g: dict(name=n, color=c) for g, (n, c, _) in GROUPS.items()},
                volC=b64gz(cort.astype(np.uint8)), volS=b64gz(sub.astype(np.uint8)), meshes=meshes)
    out = WEB / "data" / "atlas.js"
    out.write_text("window.NP_ATLAS=" + json.dumps(data, ensure_ascii=False) + ";", encoding="utf-8")
    print(f"{len(structs)}개 구조, {out.stat().st_size / 1e6:.1f} MB")


if __name__ == "__main__":
    build()
