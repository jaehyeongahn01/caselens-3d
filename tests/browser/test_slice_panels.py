"""Stage 3: independent per-panel MRI settings (modality, main orientation, slice cursor, zoom/pan), pre/intra side by side."""
from .test_split_view import start, split, wait_split, A, B
V = "window.CaseViewers.get"
def set_mod(pg, side, canonical):
    pg.evaluate(f"(m) => {V}('{side}').execute({{id: 'm', name: 'set_modality', args: {{modality: m}}}})", canonical)
def other_mod(pg, side, not_this="flair"):
    return pg.evaluate(f"(n) => {V}('{side}').getState().available_modalities.map((m) => m.canonical).find((m) => m !== n)", not_this)
def click_slice(pg, canvas_sel, fx, fy):
    b = pg.locator(canvas_sel).bounding_box()
    pg.mouse.click(b["x"] + b["width"] * fx, b["y"] + b["height"] * fy)
def cur(pg, side):
    return pg.evaluate(f"() => {V}('{side}').getState().cursor.mm")
def test_modality_and_cursor_are_independent_between_panels(page, web_url):
    start(page, web_url); split(page)
    rm = other_mod(page, "right"); set_mod(page, "left", "flair"); set_mod(page, "right", rm)
    assert page.evaluate(f"[{V}('left').getState().modality, {V}('right').getState().modality]") == ["flair", rm]
    assert page.input_value("#modSel") != page.input_value("#modSel-right")
    l0, r0 = cur(page, "left"), cur(page, "right")
    click_slice(page, "#cAx", 0.4, 0.45)                         # move the left cursor only
    l1 = cur(page, "left"); assert l1 != l0 and cur(page, "right") == r0
    click_slice(page, "#cCo-right", 0.55, 0.5)                   # move the right cursor only
    r1 = cur(page, "right"); assert r1 != r0 and cur(page, "left") == l1
    assert page.evaluate(f"[{V}('left').getState().modality, {V}('right').getState().modality]") == ["flair", rm]   # still kept
    assert page.errors == []
def test_main_orientation_per_panel(page, web_url):
    start(page, web_url); split(page)
    page.select_option("#mainSel-right", "sa")
    assert page.evaluate(f"[{V}('left').slice.main, {V}('right').slice.main]") == ["ax", "sa"]
    sizes = page.evaluate("""() => ['#paneL', '#paneR'].map((p) => [...document.querySelectorAll(p + ' .p-slices > .sl')].map((e) => Math.round(e.getBoundingClientRect().width)))""")
    assert sizes[0][0] > sizes[0][1]                              # left: axial is the large one (first)
    big = page.evaluate("() => [...document.querySelectorAll('#paneR .p-slices > .sl')].sort((a, b) => b.getBoundingClientRect().width - a.getBoundingClientRect().width)[0].querySelector('canvas').id")
    assert big == "cSa-right"
    assert page.evaluate("document.querySelector('#paneL .p-slices > .sl.main canvas').id") == "cAx"
def zoom_state(pg, side, kind="ax"):
    return pg.evaluate(f"() => {V}('{side}').slice.zoom['{kind}']")
def test_wheel_zoom_and_pan_are_per_panel_and_restored(page, web_url):
    start(page, web_url); split(page)
    b = page.locator("#cAx").bounding_box(); x, y = b["x"] + b["width"] * 0.6, b["y"] + b["height"] * 0.4
    page.mouse.move(x, y)
    for _ in range(4): page.mouse.wheel(0, -200)
    z = zoom_state(page, "left"); assert z["s"] > 1.5
    assert zoom_state(page, "right")["s"] == 1 and page.evaluate("document.getElementById('cAx-right').style.transform") == ""
    assert page.evaluate("document.getElementById('cAx').style.transform").startswith("translate")
    cur0 = cur(page, "left")
    page.mouse.move(x, y); page.mouse.down(button="right"); page.mouse.move(x + 25, y + 10, steps=5); page.mouse.up(button="right")
    z2 = zoom_state(page, "left"); assert (z2["tx"], z2["ty"]) != (z["tx"], z["ty"]) and z2["s"] == z["s"]
    assert cur(page, "left") == cur0                              # panning does not move the cursor
    for k in ("co", "sa"): assert zoom_state(page, "left", k)["s"] == 1
    # snapshot round trip and tab switch restore
    snap = page.evaluate(f"() => JSON.parse(JSON.stringify({V}('left').snapshot()))")
    assert snap["slice"]["zoom"]["ax"] == z2 and snap["slice"]["main"] == "ax"
    page.evaluate(f"(s) => {V}('left').restore(Object.assign({{}}, s, {{slice: {{main: 'co', zoom: {{ax: {{s: 1, tx: 0, ty: 0}}, co: {{s: 3, tx: 0.2, ty: 0}}, sa: {{s: 1, tx: 0, ty: 0}}}}}}}}))", snap)
    assert zoom_state(page, "left", "ax")["s"] == 1 and page.evaluate(f"{V}('left').slice.main") == "co"
    page.evaluate(f"(s) => {V}('left').restore(s)", snap)
    assert zoom_state(page, "left") == z2 and page.evaluate("document.querySelector('#cAx').parentElement.classList.contains('main')")
    page.click("#paneL .p-zoomReset"); assert zoom_state(page, "left")["s"] == 1
    assert page.errors == []
def test_zoom_survives_tab_switch_and_reload(page, web_url):
    start(page, web_url)
    b = page.locator("#cAx").bounding_box(); page.mouse.move(b["x"] + b["width"] / 2, b["y"] + b["height"] / 2)
    for _ in range(3): page.mouse.wheel(0, -200)
    page.select_option("#mainSel", "co")
    z = zoom_state(page, "left"); assert z["s"] > 1
    page.click("#tabAdd"); page.click(f'#tabMenu button[data-case="{B}"]')
    page.wait_for_function("(n) => window.NP.C && window.NP.C.name === n && document.getElementById('loading').style.display === 'none'", arg=B)
    assert zoom_state(page, "left")["s"] == 1                     # new case starts unzoomed
    page.click(f'.ctab:has-text("{A}") .tsel')
    page.wait_for_function("(n) => window.NP.C && window.NP.C.name === n && document.getElementById('loading').style.display === 'none'", arg=A)
    assert zoom_state(page, "left") == z and page.evaluate(f"{V}('left').slice.main") == "co"
    page.reload(); page.wait_for_function("() => window.CaseWorkspace && window.CaseWorkspace.ready")
    page.wait_for_function("() => document.getElementById('loading').style.display === 'none'")
    assert zoom_state(page, "left") == z and page.input_value("#mainSel") == "co"
    assert page.errors == []
def test_no_sync_between_patients_and_pre_intra_side_by_side(page, web_url):
    start(page, web_url); split(page)                             # A (013_pre) vs B (066_intra): different patients
    note = page.locator("#paneL .pnosync")
    assert note.is_visible() and "독립 좌표계" in note.inner_text() and "자동 동기화 없음" in note.inner_text()
    r0 = cur(page, "right"); click_slice(page, "#cAx", 0.3, 0.6)
    assert cur(page, "right") == r0
    page.select_option("#mainSel", "co"); page.mouse.move(*(lambda b: (b["x"] + b["width"] / 2, b["y"] + b["height"] / 2))(page.locator("#cCo").bounding_box()))
    page.mouse.wheel(0, -300)
    assert page.evaluate(f"{V}('right').slice.main") == "ax" and zoom_state(page, "right", "co")["s"] == 1
    # same case pre/intra side by side with the pair button
    page.click("#paneL .ppair")
    page.wait_for_function("() => window.CaseViewers.get('right').C && window.CaseViewers.get('right').C.name === 'ReMIND-013_intra' && document.getElementById('loading-right').style.display === 'none'", timeout=120000)
    assert page.evaluate(f"[{V}('left').C.name, {V}('right').C.name]") == [A, "ReMIND-013_intra"]
    assert page.locator("#paneL .pnosync").is_visible()
    rm = other_mod(page, "right"); set_mod(page, "left", "flair"); set_mod(page, "right", rm)
    l0, r0 = cur(page, "left"), cur(page, "right")
    click_slice(page, "#cSa-right", 0.5, 0.4)
    assert cur(page, "left") == l0 and cur(page, "right") != r0
    assert page.evaluate(f"[{V}('left').getState().modality, {V}('right').getState().modality]") == ["flair", rm]
    assert page.errors == []
