"""Stage 2: per-panel Viewer instances, left/right split, draggable divider, maximize/restore, active panel, render stop."""
import json
from .conftest import wait_case
A, B, Cc = "ReMIND-013_pre", "ReMIND-066_intra", "ReMIND-110_pre"
GL_COUNTER = """() => { window.__gl = [];
  for (const T of [HTMLCanvasElement.prototype]) { const g = T.getContext;
    T.getContext = function (type, ...a) { const c = g.call(this, type, ...a); if (c && /webgl/.test(type) && !window.__gl.includes(c)) window.__gl.push(c); return c; }; } }"""
def start(pg, web_url, case=A):
    pg.add_init_script("(" + GL_COUNTER + ")()")
    pg.goto(web_url + "index.html?case=" + case); wait_case(pg, case)
    pg.wait_for_function("() => window.CaseWorkspace.ready")
def split(pg, second=B):
    pg.click("#tabAdd"); pg.click(f'#tabMenu button[data-case="{second}"]')
    pg.wait_for_function("(n) => window.CaseWorkspace.tabs.length === 2 && window.NP.C && window.NP.C.name === n", arg=second)
    pg.click(f'.ctab:has-text("{A}") .tsel')
    pg.wait_for_function("(n) => window.NP.C && window.NP.C.name === n && document.getElementById('loading').style.display === 'none'", arg=A)
    pg.click("#splitBtn"); wait_split(pg)
def wait_split(pg):
    pg.wait_for_function("""() => { const r = window.CaseViewers.get('right'); return window.CaseWorkspace.layout.mode === 'split' && r && r.C
      && document.getElementById('loading-right').style.display === 'none'; }""", timeout=120000)
def sizes(pg):
    return pg.evaluate("""() => { const w = (s) => { const v = window.CaseViewers.get(s); return v ? { c: v.renderer.domElement.clientWidth, view: v.paneRoot.querySelector('.p-view').clientWidth } : null; };
      return { l: w('left'), r: w('right'), ratio: window.CaseWorkspace.layout.ratio }; }""")
def drag_divider(pg, dx):
    b = pg.locator("#divider").bounding_box(); x, y = b["x"] + b["width"] / 2, b["y"] + b["height"] / 2
    pg.mouse.move(x, y); pg.mouse.down(); pg.mouse.move(x + dx, y, steps=8); pg.mouse.up()
def alive_contexts(pg):
    return pg.evaluate("() => window.__gl.filter((g) => !g.isContextLost()).length")
def test_split_makes_two_independent_viewers(page, web_url):
    start(page, web_url); split(page)
    assert page.evaluate("document.querySelectorAll('#workspace > .pane > .p-view > canvas').length") == 2
    assert page.evaluate("[window.CaseViewers.get('left').C.name, window.CaseViewers.get('right').C.name]") == [A, B]
    assert page.evaluate("document.querySelector('main.cols').classList.contains('side-collapsed')")      # sidebar auto-collapses
    assert page.evaluate("document.getElementById('left').getBoundingClientRect().width") == 0
    # one main slice + two small ones in each panel
    for pane in ("#paneL", "#paneR"):
        rows = page.evaluate("(p) => { const k = [...document.querySelectorAll(p + ' .p-slices > .sl')].map((e) => e.getBoundingClientRect()); return k.map((r) => [Math.round(r.width), Math.round(r.height)]); }", pane)
        assert rows[0][0] > rows[1][0] and rows[0][1] > rows[1][1] and rows[1] == rows[2]
    # state is independent: change the right panel only
    other = page.evaluate("() => { const st = window.CaseViewers.get('right').getState(); return st.available_modalities.map((m) => m.canonical).find((m) => m !== st.modality); }")
    page.evaluate("(m) => window.CaseViewers.get('right').execute({id: 'x', name: 'set_modality', args: {modality: m}})", other)
    page.evaluate("() => window.CaseViewers.get('right').execute({id: 'y', name: 'hide_structure', args: {structure: 'brain'}})")
    l, r = page.evaluate("[window.CaseViewers.get('left').getState(), window.CaseViewers.get('right').getState()]")
    assert r["modality"] == other and r["brain"]["visible"] is False
    assert l["modality"] != other and l["brain"]["visible"] is True and l["case"]["id"] == A and r["case"]["id"] == B
    assert page.locator("#workspace .phead .psum").count() == 2 and page.locator(".pnosync").first.is_visible()
    page.click("#sideBtn")                                              # the sidebar can be reopened
    assert page.evaluate("document.getElementById('left').getBoundingClientRect().width") > 200
    assert page.errors == []
def test_divider_drag_resizes_both_renderers_with_limits_and_reset(page, web_url):
    start(page, web_url); split(page)
    s0 = sizes(page)
    assert abs(s0["l"]["view"] - s0["r"]["view"]) <= 1 and s0["l"]["c"] == s0["l"]["view"]
    drag_divider(page, 140)
    page.wait_for_function("(w) => window.CaseViewers.get('left').renderer.domElement.clientWidth > w + 100", arg=s0["l"]["c"])
    s1 = sizes(page)
    assert s1["l"]["c"] > s0["l"]["c"] + 100 and s1["r"]["c"] < s0["r"]["c"] - 100 and s1["l"]["c"] == s1["l"]["view"] and s1["r"]["c"] == s1["r"]["view"]
    assert page.evaluate("Math.abs(window.CaseViewers.get('left').camera.aspect - window.CaseViewers.get('left').paneRoot.querySelector('.p-view').clientWidth / window.CaseViewers.get('left').paneRoot.querySelector('.p-view').clientHeight)") < 0.01
    drag_divider(page, 3000)                                            # minimum width 320 px for the other panel
    s2 = sizes(page); assert s2["r"]["view"] == 320
    drag_divider(page, -3000)
    s3 = sizes(page); assert s3["l"]["view"] == 320
    h = page.locator("#divider").bounding_box()["width"]; assert h == 6
    page.locator("#divider").dblclick()                                 # 50:50
    page.wait_for_function("() => Math.abs(window.CaseWorkspace.layout.ratio - 0.5) < 1e-6")
    s4 = sizes(page); assert abs(s4["l"]["view"] - s4["r"]["view"]) <= 1
    assert page.errors == []
def test_maximize_stops_other_panel_rendering_and_restore_returns_ratio(page, web_url):
    start(page, web_url); split(page)
    drag_divider(page, 120)
    before = sizes(page)
    calls = "() => [window.CaseViewers.get('left').renderCalls, window.CaseViewers.get('right').renderCalls]"
    page.click("#paneL .pmax")
    page.wait_for_function("() => window.CaseViewers.get('right').paused")
    assert page.evaluate("getComputedStyle(document.getElementById('paneR')).display") == "none"
    assert page.evaluate("window.CaseViewers.get('right').renderer.domElement.clientWidth") == 0
    c0 = page.evaluate(calls); page.wait_for_timeout(500); c1 = page.evaluate(calls)
    assert c1[1] == c0[1] and c1[0] > c0[0]                              # hidden panel: 0 render calls, visible panel keeps rendering
    assert page.evaluate("window.CaseViewers.get('left').renderer.domElement.clientWidth") > before["l"]["c"] + before["r"]["c"] - 20
    page.click("#paneL .pmax")                                           # restore
    page.wait_for_function("() => !window.CaseViewers.get('right').paused")
    page.wait_for_timeout(300)
    after = sizes(page)
    assert abs(after["ratio"] - before["ratio"]) < 1e-9 and abs(after["l"]["c"] - before["l"]["c"]) <= 1 and abs(after["r"]["c"] - before["r"]["c"]) <= 1
    c2 = page.evaluate(calls); page.wait_for_timeout(300); assert page.evaluate(calls)[1] > c2[1]
    page.locator("#paneR .phead .ptitle").dblclick()                      # header double-click also maximizes
    page.wait_for_function("() => window.CaseWorkspace.layout.maximized === 'right' && window.CaseViewers.get('left').paused")
    assert page.evaluate("window.CaseWorkspace.activePanel") == "right"
    page.locator("#paneR .phead .ptitle").dblclick()
    page.wait_for_function("() => window.CaseWorkspace.layout.maximized === null && !window.CaseViewers.get('left').paused")
    assert page.errors == []
def test_active_panel_drives_np_sidebar_and_window_caselens(page, web_url):
    start(page, web_url); split(page)
    assert page.evaluate("window.CaseWorkspace.activePanel") == "left" and page.evaluate("window.NP.C.name") == A
    page.locator("#paneR .p-view").click(position={"x": 20, "y": 200})
    page.wait_for_function("() => window.CaseWorkspace.activePanel === 'right'")
    assert page.evaluate("window.NP.C.name") == B and page.evaluate("window.NP.renderer === window.CaseViewers.get('right').renderer")
    assert page.evaluate("window.CaseLens.getState().case.id") == B
    assert page.locator("#paneR.active").count() == 1 and page.locator("#paneR .pbadge").is_visible() and not page.locator("#paneL .pbadge").is_visible()
    before = page.evaluate("window.CaseViewers.get('left').getState().camera")
    page.evaluate("window.CaseLens.execute({id: 'q', name: 'set_camera_view', args: {view: 'top'}})")   # window.CaseLens acts on the active (right) panel
    assert page.evaluate("window.CaseViewers.get('right').getState().camera.preset") == "top"
    assert page.evaluate("window.CaseViewers.get('left').getState().camera") == before
    page.click("#sideBtn")
    assert page.evaluate("document.getElementById('caseSel').value") == B       # the sidebar shows the active panel
    page.locator("#paneL .p-view").click(position={"x": 20, "y": 200})
    page.wait_for_function("() => window.CaseWorkspace.activePanel === 'left'")
    assert page.evaluate("document.getElementById('caseSel').value") == A and page.evaluate("window.NP.C.name") == A
    assert page.evaluate("window.CaseWorkspace.tabs.find(t => t.id === window.CaseWorkspace.active).caseId") == A
    assert page.errors == []
def test_webgl_contexts_stay_at_most_two_and_unsplit_releases_one(page, web_url):
    start(page, web_url)
    assert alive_contexts(page) == 1
    split(page)
    assert alive_contexts(page) == 2
    page.click("#splitBtn")                                             # 분할 해제
    page.wait_for_function("() => window.CaseWorkspace.layout.mode === 'single' && !window.CaseViewers.get('right')")
    page.wait_for_function("() => window.__gl.filter((g) => !g.isContextLost()).length === 1")
    assert page.evaluate("document.querySelectorAll('#workspace canvas').length") >= 1 and page.evaluate("document.querySelectorAll('#workspace > .pane').length") == 1
    page.click("#splitBtn"); wait_split(page)
    assert alive_contexts(page) <= 2
    assert page.evaluate("document.querySelector('main.cols').classList.contains('side-collapsed')")
    assert page.errors == []
def test_split_survives_reload_and_closing_a_panel_keeps_the_other(page, web_url):
    start(page, web_url); split(page)
    drag_divider(page, -100)
    ratio = page.evaluate("window.CaseWorkspace.layout.ratio")
    page.reload(); wait_case(page, A); wait_split(page)
    page.wait_for_function("() => window.CaseWorkspace.ready")
    assert abs(page.evaluate("window.CaseWorkspace.layout.ratio") - ratio) < 1e-9
    assert page.evaluate("[window.CaseViewers.get('left').C.name, window.CaseViewers.get('right').C.name]") == [A, B]
    page.click("#paneL .pclose")                                        # closing the left panel keeps the right one (now the single panel)
    page.wait_for_function("(n) => window.CaseWorkspace.layout.mode === 'single' && window.NP.C && window.NP.C.name === n && document.getElementById('loading').style.display === 'none'", arg=B)
    assert page.locator(".ctab").count() == 2 and page.evaluate("window.CaseViewers.sides().length") == 1
    assert page.errors == []
def test_tab_click_targets_active_panel_and_close_tab_in_split_collapses(page, web_url):
    start(page, web_url); split(page)
    page.click("#tabAdd"); page.click(f'#tabMenu button[data-case="{Cc}"]')              # new tab opens in the active (left) panel
    page.wait_for_function("(n) => window.CaseViewers.get('left').C.name === n", arg=Cc)
    assert page.evaluate("window.CaseViewers.get('right').C.name") == B and page.locator(".ctab").count() == 3
    page.click(f'.ctab:has-text("{B}") .tsel')                          # tab shown in the other panel: just focus that panel
    page.wait_for_function("() => window.CaseWorkspace.activePanel === 'right'")
    page.click(f'.ctab:has-text("{A}") .tsel')                          # not shown: loads into the active (right) panel
    page.wait_for_function("(n) => window.CaseViewers.get('right').C.name === n", arg=A)
    assert page.evaluate("window.CaseViewers.get('left').C.name") == Cc
    page.click(f'.ctab:has-text("{B}") .tx')                            # closing a hidden tab changes nothing visible
    assert page.evaluate("window.CaseWorkspace.layout.mode") == "split"
    page.click(f'.ctab:has-text("{Cc}") .tx')                           # one tab left: split collapses to it
    page.wait_for_function("(n) => window.CaseWorkspace.layout.mode === 'single' && window.NP.C && window.NP.C.name === n", arg=A)
    assert page.locator(".ctab").count() == 1 and alive_contexts(page) <= 2
    assert page.errors == []
