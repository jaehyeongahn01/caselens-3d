"""단계 3과 6: PyVista 단일 창 UI (중앙 3D, 왼쪽 표시 설정, 오른쪽 경로 분석, 하단 MRI 단면 3개)."""
import numpy as np
import nibabel as nib
import pyvista as pv
from nibabel.orientations import io_orientation, apply_orientation, ornt_transform, axcodes2ornt, inv_ornt_aff
from .case import Case, LABELS, LABEL_COLORS
from .mesh import mask_to_mesh, tumor_stats
from .approach import (default_target, preset_candidates, snap_to_surface, shortest_straight_depth,
                       Path, path_from_direction, direction_from_angles)
from .metrics import DistanceCache, evaluate_path, metrics_table

FONT = "/Library/Fonts/Arial Unicode.ttf"   # VTK 기본 글꼴에는 한글이 없다
PATH_COLORS = ["magenta", "cyan", "orange", "white", "deepskyblue", "violet"]
LABEL_OPACITY = {1: 0.9, 2: 0.25, 3: 0.95, 4: 0.5}


def to_ras(case: Case, arr):
    """볼륨을 RAS+ 축 순서로 바꾸고 (배열, affine)을 돌려준다. ImageData에 그대로 올리기 위함."""
    cur = io_orientation(case.affine)
    tr = ornt_transform(cur, axcodes2ornt(("R", "A", "S")))
    out = apply_orientation(arr, tr)
    aff = case.affine @ inv_ornt_aff(tr, arr.shape)
    return np.ascontiguousarray(out), aff


def make_grid(case, arr, name):
    a, aff = to_ras(case, arr)
    g = pv.ImageData(dimensions=a.shape, spacing=tuple(np.abs(np.diag(aff)[:3])), origin=tuple(aff[:3, 3]))
    g.point_data[name] = a.ravel(order="F").astype(np.float32)
    return g


class Scene:
    def __init__(self, case: Case, off_screen=False, window_size=(1700, 1000)):
        self.case, self.off = case, off_screen
        self.cache = DistanceCache(case)
        self.target, self.target_mask = default_target(case)
        self.paths = preset_candidates(case, self.target)
        self.shortest = shortest_straight_depth(case, self.target)
        self.results = []
        self.cursor = self.target.copy()       # 단면이 보여 줄 세계 좌표
        self.modality = "t1c"
        self.show = {"brain": True, "slices": True, **{f"L{k}": True for k in LABELS}, "paths": True}
        self.seg_grid = make_grid(case, case.seg.astype(np.float32), "seg")
        self.vol_grids = {}
        self.meshes = {"brain": mask_to_mesh(case, case.brain, 1.5, 30)}
        for k in LABELS:
            self.meshes[f"L{k}"] = mask_to_mesh(case, case.seg == k)
        self.stats = {k: tumor_stats(case, case.seg == k) for k in LABELS}
        self.pl = pv.Plotter(shape=(2, 3), groups=[(0, slice(None))], row_weights=[3, 1],
                             window_size=list(window_size), off_screen=off_screen,
                             title=f"NeuroPath 3D - {case.name}")
        self.recompute()

    # ---------- 계산 ----------
    def recompute(self):
        self.results = [evaluate_path(self.case, self.cache, p, shortest_depth=self.shortest) for p in self.paths]

    def grid(self, mod):
        if mod not in self.vol_grids:
            self.vol_grids[mod] = make_grid(self.case, self.case.volumes[mod], "v")
        return self.vol_grids[mod]

    # ---------- 그리기 ----------
    def draw_3d(self):
        pl = self.pl
        pl.subplot(0, 0)
        pl.set_background("black")
        if self.show["brain"] and self.meshes["brain"] is not None:
            pl.add_mesh(self.meshes["brain"], color="lightgray", opacity=0.10, smooth_shading=True, name="brain", pickable=True)
        else:
            pl.remove_actor("brain", reset_camera=False)
        for k in LABELS:
            n = f"L{k}"
            if self.show[n] and self.meshes[n] is not None:
                pl.add_mesh(self.meshes[n], color=LABEL_COLORS[k], opacity=LABEL_OPACITY[k], smooth_shading=True, name=n, pickable=False)
            else:
                pl.remove_actor(n, reset_camera=False)
        pl.add_mesh(pv.Sphere(radius=1.8, center=self.target), color="yellow", name="target", pickable=False)
        for i, p in enumerate(self.paths):
            n = f"path{i}"
            if self.show["paths"]:
                c = PATH_COLORS[i % len(PATH_COLORS)]
                pl.add_mesh(pv.Tube(pointa=p.entry, pointb=p.target, radius=0.9), color=c, name=n, pickable=False)
                pl.add_mesh(pv.Sphere(radius=2.2, center=p.entry), color=c, name=n + "e", pickable=False)
                pl.add_point_labels([p.entry], [p.name], font_size=22, text_color=c, shape=None, show_points=False,
                                    always_visible=True, name=n + "t", pickable=False)
            else:
                for s in ("", "e", "t"):
                    pl.remove_actor(n + s, reset_camera=False)
        # 단면 위치 표시 (십자 평면)
        for ax, nrm in enumerate(np.eye(3)):
            nm = f"cross{ax}"
            if self.show["slices"]:
                size = 120
                a, b = [i for i in range(3) if i != ax]
                pl_mesh = pv.Plane(center=self.cursor, direction=nrm, i_size=size, j_size=size)
                pl.add_mesh(pl_mesh, color="white", opacity=0.05, name=nm, pickable=False)
            else:
                pl.remove_actor(nm, reset_camera=False)

    def draw_slices(self):
        pl, cur = self.pl, self.cursor
        vol = self.grid(self.modality)
        specs = [("Axial", 2, (0, 0, -1), (0, 1, 0), "z"), ("Coronal", 1, (0, 1, 0), (0, 0, 1), "y"), ("Sagittal", 0, (1, 0, 0), (0, 0, 1), "x")]
        for col, (title, ax, view, up, nm) in enumerate(specs):
            pl.subplot(1, col)
            pl.set_background("black")
            normal = np.eye(3)[ax]
            sl = vol.slice(normal=normal, origin=cur)
            pl.add_mesh(sl, scalars="v", cmap="gray", clim=[0, 1], show_scalar_bar=False, name="img", lighting=False, pickable=False)
            sg = self.seg_grid.slice(normal=normal, origin=cur)
            if sg.n_points:
                for k in LABELS:
                    if not self.show[f"L{k}"]:
                        continue
                    part = sg.threshold([k - 0.5, k + 0.5], scalars="seg")
                    if part.n_cells:
                        pl.add_mesh(part, color=LABEL_COLORS[k], opacity=0.45, name=f"seg{k}", lighting=False, pickable=False)
                    else:
                        pl.remove_actor(f"seg{k}", reset_camera=False)
            # 경로와 평면의 교차 지점을 점으로 표시
            c = np.array(cur) + 0
            pl.add_mesh(pv.Sphere(radius=1.2, center=c), color="yellow", name="cur", lighting=False, pickable=False)
            focal = np.array(cur)
            pl.camera_position = [tuple(focal + 400 * np.array(view)), tuple(focal), up]
            pl.camera.enable_parallel_projection()
            pl.camera.parallel_scale = 95
            pl.add_text(f"{title}  {nm}={cur['xyz'.index(nm)]:.0f} mm  [{self.modality}]", position="upper_left", font_size=9, name="stitle", color="white", font_file=FONT)

    def panel_text(self):
        c = self.case
        left = ["[표시 설정]  (키보드)",
                "b 뇌 / 1~4 종양 라벨 / p 경로 / s 십자평면",
                "m 모달리티 변경 / a 마지막 클릭 점으로 경로 추가",
                "3D 화면 클릭: 그 위치의 단면으로 이동",
                "", "[데이터 구분]",
                "환자 데이터: BraTS 정답 마스크 + 구조 MRI",
                "표준 Atlas: 없음 (Phase 2)", "교육용 가상 구조: 없음 (Phase 2)", "",
                f"케이스: {c.name}"]
        for k in LABELS:
            s = self.stats[k]
            left.append(f"L{k} {LABELS[k].split()[0]}: {s['volume_ml']} mL" if s["volume_ml"] else f"L{k} {LABELS[k].split()[0]}: 없음")
        left.append(f"목표점(노랑): 라벨1+3의 중심 {np.round(self.target, 0)}")
        right = ["[경로 분석]  (기하학적 값만 표시)"]
        for r in self.results:
            right += ["", f"경로 {r['path']}  길이 {r['path_length_mm']} mm",
                      f"  뇌 내부 통과 {r['brain_traversal_mm']} mm",
                      f"  첫 종양 라벨 접촉 전 {r['healthy_traversal_mm']} mm",
                      f"  최단 직선 대비 {r.get('length_vs_shortest', '-')}배"]
            for s in r["structures"]:
                if s.get("present") and s["traversal_mm"] > 0:
                    right.append(f"  {s['structure'].split()[0]} 통과 {s['traversal_mm']} mm")
        right += ["", "출처: 환자 데이터(BraTS 정답 라벨)", "교육용 비교이며 임상 안전거리나", "위험도를 뜻하지 않습니다.", f"* 혈관/신경섬유/기능영역 정보 없음"]
        return "\n".join(left), "\n".join(right)

    def draw_text(self):
        self.pl.subplot(0, 0)
        l, r = self.panel_text()
        self.pl.add_text(l, position="upper_left", font_size=8, color="white", name="ltxt", font_file=FONT)
        self.pl.add_text(r, position="upper_right", font_size=8, color="white", name="rtxt", font_file=FONT)

    def refresh(self):
        self.draw_3d(); self.draw_slices(); self.draw_text()
        self.pl.render()

    # ---------- 상호작용 ----------
    def toggle(self, key):
        self.show[key] = not self.show[key]
        self.refresh()

    def on_pick(self, point):
        if point is None:
            return
        self.cursor = np.array(point, float)
        self.last_pick = self.cursor.copy()
        self.refresh()

    def add_path(self):
        if not hasattr(self, "last_pick"):
            return
        entry = snap_to_surface(self.case, self.last_pick, self.target)
        name = chr(ord("A") + len(self.paths))
        self.paths.append(Path(name, entry, self.target.copy(), "picked"))
        self.results.append(evaluate_path(self.case, self.cache, self.paths[-1], shortest_depth=self.shortest))
        self.refresh()

    def cycle_modality(self):
        order = list(self.case.volumes)
        self.modality = order[(order.index(self.modality) + 1) % len(order)]
        self.refresh()

    def build(self):
        pl = self.pl
        self.draw_3d()
        pl.subplot(0, 0); pl.camera_position = "xz"; pl.camera.azimuth = 30; pl.camera.elevation = 20; pl.reset_camera(); pl.camera.zoom(1.6)
        self.draw_slices(); self.draw_text()
        if not self.off:
            pl.subplot(0, 0)
            pl.enable_point_picking(callback=self.on_pick, use_picker=True, show_message=False, show_point=False, left_clicking=True)
            for key, fn in {"b": lambda: self.toggle("brain"), "p": lambda: self.toggle("paths"), "s": lambda: self.toggle("slices"),
                            "1": lambda: self.toggle("L1"), "2": lambda: self.toggle("L2"), "3": lambda: self.toggle("L3"), "4": lambda: self.toggle("L4"),
                            "m": self.cycle_modality, "a": self.add_path}.items():
                pl.add_key_event(key, fn)
        return pl

    def show_window(self):
        self.build().show()

    def screenshot(self, path):
        self.build().show(screenshot=str(path))
