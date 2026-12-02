"""window.CaseLens dispatcher: the 9 allow-listed commands, validation, rejection without clamping, busy guard."""
import pytest
from .conftest import wait_case

CASES = ["BraTS-GLI-02338-100", "ReMIND-013_pre"]
ERR_CODES = {"unknown_command", "invalid_args", "out_of_range", "unavailable", "busy"}


def run(pg, cmd):
    return pg.evaluate("(c) => window.CaseLens.execute(c)", cmd)


def state(pg):
    return pg.evaluate("() => window.CaseLens.getState()")
def panel_state(pg, side=None):
    """The schema-1 state of one panel (default: the active one) out of the schema-2 state."""
    return pg.evaluate("(s) => { const g = window.CaseLens.getState(); return g.viewers[s || g.active]; }", side)


def open_case(pg, web_url, name):
    pg.goto(web_url + "index.html?case=" + name)
    wait_case(pg, name)


def ok(pg, name, args=None):
    r = run(pg, {"id": "t1", "name": name, "args": args or {}})
    assert r["ok"] is True and r["error"] is None, r
    assert r["id"] == "t1"
    assert r["state"] == panel_state(pg) and r["viewer"] == "left"          # the reply carries the target panel's post-command state
    return r["state"]


def fail(pg, cmd, code):
    before = panel_state(pg)
    r = run(pg, cmd)
    assert r["ok"] is False and r["error"]["code"] == code, r
    assert r["error"]["code"] in ERR_CODES and r["error"]["message"]
    assert r["state"] == before == panel_state(pg)     # a rejected command changes nothing
    return r


@pytest.mark.parametrize("name", CASES)
def test_all_commands(page, web_url, name):
    open_case(page, web_url, name)
    s0 = state(page)
    assert s0["schema"] == 2 and s0["busy"] is False and s0["case"]["id"] == name
    assert s0["active"] == "left" and s0["viewers"]["right"] is None and s0["viewers"]["left"]["schema"] == 1
    assert s0["layout"] == {"mode": "single", "ratio": 0.5, "maximized": None}
    assert {k: v for k, v in s0.items() if k not in ("schema", "layout", "active", "viewers")} == {k: v for k, v in s0["viewers"]["left"].items() if k != "schema"}   # schema-1 fields flattened
    keys = list(s0["structures"])
    with_vox = [k for k in keys if s0["structures"][k]["volume_ml"]]
    assert with_vox
    tumor = with_vox[-1]
    assert page.evaluate("window.CaseLens.version") == 1
    assert page.evaluate("Object.isFrozen(window.CaseLens)")

    # set_camera_view: every preset, preset name is reported, user orbit clears it
    for v in ["front", "back", "left", "right", "top", "bottom", "home"]:
        assert ok(page, "set_camera_view", {"view": v})["camera"]["preset"] == v
    box = page.evaluate("(() => { const r = document.querySelector('#view canvas').getBoundingClientRect(); return [r.x + r.width / 2, r.y + r.height / 2 - 60]; })()")
    page.mouse.move(box[0], box[1]); page.mouse.wheel(0, 100)   # over the canvas, above the bottom toolbar
    assert state(page)["camera"]["preset"] is None
    pos_front = ok(page, "set_camera_view", {"view": "front"})["camera"]["position"]
    assert pos_front[1] > ok(page, "set_camera_view", {"view": "back"})["camera"]["position"][1]

    # set_modality: canonical names and legacy aliases
    mods = [m["canonical"] for m in s0["available_modalities"]]
    for m in mods:
        assert ok(page, "set_modality", {"modality": m})["modality"] == m
    assert ok(page, "set_modality", {"modality": "FLAIR"})["modality"] == "flair"
    assert ok(page, "set_modality", {"modality": "t2f"})["modality"] == "flair"
    assert page.evaluate("document.getElementById('modSel').selectedOptions[0].dataset.canonical") == "flair"

    # focus_tumor: cursor lands on the tumor, camera target follows
    s = ok(page, "focus_tumor", {})
    assert s["camera"]["preset"] is None
    assert max(abs(a - b) for a, b in zip(s["camera"]["target"], s["cursor"]["mm"])) < 1.5   # cursor snaps to a voxel
    assert s["cursor"]["structure_at_cursor"] is not None
    for mode in page.evaluate("Object.keys(window.NP.C.meta.focus.groups)"):
        ok(page, "focus_tumor", {"mode": mode})

    # set_slice_position by mm and by voxel; no clamping
    s = ok(page, "set_slice_position", {"vox": [10, 11, 12]})
    assert s["cursor"]["vox"] == [10, 11, 12]
    mm = s["cursor"]["mm"]
    s = ok(page, "set_slice_position", {"mm": [mm[0] + 5, mm[1], mm[2]]})
    assert s["cursor"]["vox"][0] == 15 and s["cursor"]["vox"][1:] == [11, 12]
    assert "z=" in page.inner_text("#capAx")

    # show / hide structures
    for k in keys:
        assert ok(page, "hide_structure", {"structure": k})["structures"][k]["visible"] is False
        assert page.evaluate("(k) => document.getElementById('vL' + window.NP.C.meta.labels.find((l) => l.key === k).id).checked", k) is False
        assert ok(page, "show_structure", {"structure": k})["structures"][k]["visible"] is True
    assert ok(page, "hide_structure", {"structure": "brain"})["brain"]["visible"] is False
    assert ok(page, "show_structure", {"structure": "brain"})["brain"]["visible"] is True

    # set_brain_opacity: both bounds are accepted
    assert ok(page, "set_brain_opacity", {"value": 0.3})["brain"]["opacity"] == 0.3
    assert ok(page, "set_brain_opacity", {"value": 0.03})["brain"]["opacity"] == 0.03
    assert ok(page, "set_brain_opacity", {"value": 0.6})["brain"]["opacity"] == 0.6
    assert page.evaluate("document.getElementById('brainOp').value") == "60"

    # highlight_segmentation: raises one, dims the others, hide clears it, reset restores
    s = ok(page, "highlight_segmentation", {"structure": tumor})
    assert s["highlight"] == tumor and s["structures"][tumor]["highlighted"] is True
    ok(page, "hide_structure", {"structure": tumor})
    assert state(page)["highlight"] is None
    ok(page, "highlight_segmentation", {"structure": tumor})
    assert state(page)["structures"][tumor]["visible"] is True
    # reset_view returns to the default state
    ok(page, "hide_structure", {"structure": "brain"})
    ok(page, "set_modality", {"modality": mods[-1]})
    s = ok(page, "reset_view")
    assert s["highlight"] is None and s["brain"] == {"visible": True, "opacity": 0.12}
    assert s["camera"]["preset"] == "home" and s["modality"] == s0["modality"]
    assert all(v["visible"] and not v["highlighted"] for v in s["structures"].values())
    assert s["head"]["visible"] is False
    assert max(abs(a - b) for a, b in zip(s["cursor"]["mm"], s["target_mm"])) < 1.0
    assert page.errors == []


def test_highlight_changes_3d_and_slices(page, web_url):
    open_case(page, web_url, "ReMIND-013_pre")
    ops = "Object.fromEntries(Object.entries(window.NP.tumorMeshes).map(([l, m]) => [l, m.material.opacity]))"
    base = page.evaluate(ops)
    base_img = page.evaluate("document.getElementById('cAx').toDataURL()")
    ok(page, "highlight_segmentation", {"structure": "tumor"})
    hl = page.evaluate(ops)
    assert hl["3"] == 1 and hl["1"] == pytest.approx(base["1"] * 0.25) and hl["2"] == pytest.approx(base["2"] * 0.25)
    assert page.evaluate("document.getElementById('cAx').toDataURL()") != base_img
    ok(page, "reset_view")
    assert page.evaluate(ops) == base
    assert page.evaluate("document.getElementById('cAx').toDataURL()") == base_img


@pytest.mark.parametrize("name", CASES)
def test_rejections(page, web_url, name):
    open_case(page, web_url, name)
    keys = list(state(page)["structures"])
    fail(page, {"name": "rm_rf"}, "unknown_command")
    fail(page, {"name": "load_data"}, "unknown_command")
    fail(page, {"name": "constructor"}, "unknown_command")
    fail(page, {"name": "__proto__"}, "unknown_command")
    fail(page, {"name": "toString", "args": {}}, "unknown_command")
    fail(page, {"name": 5}, "invalid_args")
    fail(page, {"args": {}}, "invalid_args")
    fail(page, "set_modality", "invalid_args")
    fail(page, None, "invalid_args")
    fail(page, {"name": "reset_view", "evil": 1}, "invalid_args")
    fail(page, {"name": "reset_view", "args": {"x": 1}}, "invalid_args")
    fail(page, {"name": "reset_view", "args": [1]}, "invalid_args")
    # opacity: out of range is rejected, never clamped
    for v in (0.9, 0.02, 0.61, 0, -1, 1e9):
        fail(page, {"name": "set_brain_opacity", "args": {"value": v}}, "out_of_range")
    for v in ("0.1", None, True, [0.1]):
        fail(page, {"name": "set_brain_opacity", "args": {"value": v}}, "invalid_args")
    fail(page, {"name": "set_brain_opacity", "args": {}}, "invalid_args")
    fail(page, {"name": "set_brain_opacity", "args": {"value": 0.1, "x": 1}}, "invalid_args")
    assert page.evaluate("document.getElementById('brainOp').value") == "12"
    # camera
    for v in ("up", "", "constructor", "__proto__", "FRONT", 3, None):
        fail(page, {"name": "set_camera_view", "args": {"view": v}}, "invalid_args")
    # modality
    fail(page, {"name": "set_modality", "args": {"modality": "ct"}}, "invalid_args")
    fail(page, {"name": "set_modality", "args": {"modality": 1}}, "invalid_args")
    fail(page, {"name": "set_modality", "args": {"modality": "__proto__"}}, "invalid_args")
    fail(page, {"name": "set_modality", "args": {"modality": "t2_blade"}}, "unavailable")
    # structures
    for n in ("show_structure", "hide_structure", "highlight_segmentation"):
        fail(page, {"name": n, "args": {"structure": "liver"}}, "invalid_args")
        fail(page, {"name": n, "args": {"structure": "__proto__"}}, "invalid_args")
        fail(page, {"name": n, "args": {"structure": 3}}, "invalid_args")
        fail(page, {"name": n, "args": {}}, "invalid_args")
    fail(page, {"name": "highlight_segmentation", "args": {"structure": "brain"}}, "invalid_args")
    fail(page, {"name": "focus_tumor", "args": {"mode": "everything"}}, "invalid_args")
    fail(page, {"name": "focus_tumor", "args": {"mode": "__proto__"}}, "invalid_args")
    # slice position: outside the volume is rejected and the cursor stays
    dims = page.evaluate("window.NP.C.dims")
    for a in ({"vox": [-1, 0, 0]}, {"vox": [dims[0], 0, 0]}, {"vox": [0, 0, dims[2]]}, {"vox": [0, dims[1] + 50, 0]},
              {"mm": [1e6, 0, 0]}, {"mm": [0, -1e6, 0]}):
        fail(page, {"name": "set_slice_position", "args": a}, "out_of_range")
    for a in ({}, {"vox": [1, 2, 3], "mm": [1, 2, 3]}, {"vox": [1, 2]}, {"vox": [1.5, 2, 3]}, {"vox": ["1", 2, 3]},
              {"mm": [None, 0, 0]}, {"mm": 5}, {"x": 1}):
        fail(page, {"name": "set_slice_position", "args": a}, "invalid_args")
    # last valid voxel is accepted
    assert ok(page, "set_slice_position", {"vox": [dims[0] - 1, dims[1] - 1, dims[2] - 1]})["cursor"]["vox"] == [d - 1 for d in dims]
    assert page.errors == []


def test_remind_unavailable_and_head(page, web_url):
    open_case(page, web_url, "ReMIND-013_pre")
    s = state(page)
    assert s["head"]["present"] is True and s["head"]["visible"] is False
    assert s["features"] == {"atlas": False, "vessel": False, "paths": False}
    s = ok(page, "show_structure", {"structure": "head"})
    assert s["head"]["visible"] is True and page.evaluate("window.NP.head.visible") is True
    ok(page, "hide_structure", {"structure": "head"})
    assert page.evaluate("window.NP.head.visible") is False
    # intra: no T1ce, no head mesh is not expected (013 has one); t1ce is unavailable
    r = run(page, {"name": "load_case", "args": {"case_id": "ReMIND-013_intra"}})
    assert r["ok"] is True and r["state"]["case"]["id"] == "ReMIND-013_intra" and r["state"]["busy"] is False
    assert r["state"]["case"]["timepoint"] == "intra" and r["state"]["case"]["patient_id"] == "ReMIND-013"
    fail(page, {"name": "set_modality", "args": {"modality": "t1ce"}}, "unavailable")
    fail(page, {"name": "set_modality", "args": {"modality": "t1c"}}, "unavailable")
    assert ok(page, "set_modality", {"modality": "t2_blade"})["modality"] == "t2_blade"
    ok(page, "focus_tumor")
    assert page.errors == []


def test_busy_guard_and_load_case(page, web_url):
    open_case(page, web_url, "BraTS-GLI-02338-100")
    res = page.evaluate("""async () => {
      const L = window.CaseLens;
      const loading = L.execute({id: 'L', name: 'load_case', args: {case_id: 'ReMIND-013_pre'}});   // not awaited yet
      const during = await L.execute({id: 'D', name: 'set_camera_view', args: {view: 'front'}});
      const during2 = await L.execute({id: 'E', name: 'load_case', args: {case_id: 'BraTS-GLI-02338-100'}});
      const busyState = L.getState();
      const done = await loading;
      return {during, during2, busyState, done};
    }""")
    assert res["during"]["ok"] is False and res["during"]["error"]["code"] == "busy" and res["during"]["id"] == "D"
    assert res["during"]["state"]["busy"] is True
    assert res["during2"]["error"]["code"] == "busy"
    assert res["busyState"]["busy"] is True and res["busyState"]["case"]["id"] == "BraTS-GLI-02338-100"
    assert res["done"]["ok"] is True and res["done"]["state"]["busy"] is False
    assert res["done"]["state"]["case"]["id"] == "ReMIND-013_pre"
    assert res["done"]["state"] == panel_state(page)
    # load_case input is validated; unknown case does not start a load
    fail(page, {"name": "load_case", "args": {"case_id": "ReMIND-999_pre"}}, "invalid_args")
    fail(page, {"name": "load_case", "args": {"case_id": "../../etc/passwd"}}, "invalid_args")
    fail(page, {"name": "load_case", "args": {}}, "invalid_args")
    assert state(page)["busy"] is False
    # back to BraTS: commands work again, label set is restored
    r = run(page, {"name": "load_case", "args": {"case_id": "BraTS-GLI-02338-100"}})
    assert r["ok"] and list(r["state"]["structures"]) == ["netc", "snfh", "et", "rc"]
    assert r["state"]["features"] == {"atlas": True, "vessel": True, "paths": True}
    assert ok(page, "set_modality", {"modality": "t1ce"})["modality"] == "t1ce"
    assert page.errors == []


def test_agent_text_never_becomes_markup(page, web_url):
    open_case(page, web_url, "ReMIND-013_pre")
    evil = '<img src=x onerror="window.__pwned=1">'
    before = page.evaluate("document.querySelectorAll('img').length")
    for cmd in ({"name": evil}, {"id": evil, "name": "set_camera_view", "args": {"view": evil}},
                {"name": "show_structure", "args": {"structure": evil}}, {"name": "set_modality", "args": {"modality": evil}}):
        r = run(page, cmd)
        assert r["ok"] is False
    run(page, {"id": evil, "name": "set_camera_view", "args": {"view": "left"}})
    assert page.evaluate("document.querySelectorAll('img').length") == before
    assert page.evaluate("window.__pwned") is None
    assert "<" not in page.inner_text("#status")
    assert page.evaluate("document.getElementById('status').children.length") == 0
# ---- Stage 4: the `viewer` envelope field targets the left or right panel (an AI command never changes the active panel)
def test_viewer_envelope_targets_one_panel(page, web_url):
    from .test_split_view import A, B, split, start
    start(page, web_url); split(page)
    other = lambda s: next(m["canonical"] for m in s["available_modalities"] if m["canonical"] != s["modality"])
    l0, r0 = panel_state(page, "left"), panel_state(page, "right")
    want = other(r0)
    r = run(page, {"id": "R1", "name": "set_modality", "args": {"modality": want}, "viewer": "right"})
    assert r["ok"] is True and r["viewer"] == "right" and r["state"]["case"]["id"] == B and r["state"]["modality"] == want
    assert panel_state(page, "left") == l0 and panel_state(page, "right")["modality"] == want      # only the right panel changed
    g = state(page)
    assert g["active"] == "left" and g["modality"] == l0["modality"] and g["viewers"]["right"]["modality"] == want   # active panel unchanged, flattened fields = left
    assert page.evaluate("window.CaseViewers.active") == "left"
    assert page.evaluate("[document.getElementById('paneR').classList.contains('aiflash'), document.getElementById('paneL').classList.contains('aiflash')]") == [True, False]
    page.wait_for_function("() => !document.getElementById('paneR').classList.contains('aiflash')", timeout=4000)      # the flash lasts about 1.5 s
    # without `viewer` and with `active`: the active panel (left)
    want_l = other(l0)
    assert run(page, {"id": "L1", "name": "set_modality", "args": {"modality": want_l}})["viewer"] == "left"
    assert panel_state(page, "left")["modality"] == want_l and panel_state(page, "right")["modality"] == want
    page.evaluate("() => window.CaseViewers.setActive('right')")
    assert run(page, {"id": "A1", "name": "reset_view", "viewer": "active"})["viewer"] == "right"
    assert state(page)["active"] == "right"
    # errors: bad viewer, case id of the other panel (stale), matching case id is fine; nothing changes
    before = state(page)
    r = run(page, {"id": "E1", "name": "reset_view", "viewer": "middle"})
    assert r["ok"] is False and r["error"]["code"] == "invalid_args"
    r = run(page, {"id": "E2", "name": "reset_view", "viewer": "left", "case_id": B})
    assert r["ok"] is False and r["error"]["code"] == "stale_command" and r["viewer"] == "left"
    assert run(page, {"id": "E3", "name": "reset_view", "viewer": "left", "case_id": A})["ok"] is True
    assert panel_state(page, "right") == before["viewers"]["right"]
    assert page.errors == []
def test_no_such_viewer_in_single_layout(page, web_url):
    open_case(page, web_url, "ReMIND-013_pre")
    before = panel_state(page)
    r = run(page, {"id": "N1", "name": "set_modality", "args": {"modality": "flair"}, "viewer": "right"})
    assert r["ok"] is False and r["error"]["code"] == "no_such_viewer" and r["state"] == before == panel_state(page)
    assert run(page, {"id": "N2", "name": "reset_view", "viewer": "left"})["ok"] is True
    assert page.errors == []
