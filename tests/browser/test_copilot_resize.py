"""Copilot panel: drag handle resizes the column (3D view follows), double-click resets, width and text size persist."""
from .conftest import wait_case

CASE = "ReMIND-013_pre"

def open_viewer(pg, web_url):
    pg.goto(web_url + "index.html?case=" + CASE)
    wait_case(pg, CASE)

def geom(pg):
    return pg.evaluate("""() => { const r = document.getElementById('right').getBoundingClientRect(), v = document.getElementById('view'),
        c = window.NP.renderer.domElement; return { panel: Math.round(r.width), view: v.clientWidth, viewH: v.clientHeight, canvas: c.clientWidth,
        aspect: window.NP.camera.aspect, w: window.innerWidth }; }""")

def drag(pg, dx):
    b = pg.locator("#clResize").bounding_box()
    x, y = b["x"] + b["width"] / 2, b["y"] + b["height"] / 2
    pg.mouse.move(x, y); pg.mouse.down(); pg.mouse.move(x + dx, y, steps=6); pg.mouse.up()

def test_drag_resize_updates_3d_persists_and_resets(page, web_url):
    open_viewer(page, web_url)
    g0 = geom(page)
    assert g0["panel"] == 380
    drag(page, -200)
    page.wait_for_function("() => document.getElementById('right').getBoundingClientRect().width > 500")
    g1 = geom(page)
    assert g1["panel"] == 580 and g1["view"] < g0["view"] - 150
    assert g1["canvas"] == g1["view"] and abs(g1["aspect"] - g1["view"] / g1["viewH"]) < 0.01
    assert abs(g1["aspect"] - g0["aspect"]) > 0.05
    drag(page, 3000)                                    # dragging right stops at the default width (minimum)
    assert geom(page)["panel"] == 380
    drag(page, -3000)                                   # maximum keeps the 3D view at 560px or more
    gm = geom(page)
    assert gm["view"] >= 560 and gm["view"] <= 562 and gm["panel"] < gm["w"] * 0.6
    drag(page, 3000); drag(page, -150)
    assert geom(page)["panel"] == 530
    page.reload(); wait_case(page, CASE)
    assert geom(page)["panel"] == 530 and page.evaluate("localStorage.getItem('cl.copilot.width')") == "530"
    g2 = geom(page)
    assert g2["canvas"] == g2["view"] and abs(g2["aspect"] - g2["view"] / g2["viewH"]) < 0.01
    page.locator("#clResize").dblclick()
    page.wait_for_function("() => document.getElementById('right').getBoundingClientRect().width === 380")
    assert geom(page)["view"] == g0["view"]
    page.reload(); wait_case(page, CASE)
    assert geom(page)["panel"] == 380
    assert not page.errors

def test_text_size_buttons_persist(page, web_url):
    open_viewer(page, web_url)
    fs = lambda: page.evaluate("parseFloat(getComputedStyle(document.getElementById('clChatLog')).fontSize)")
    w0, base = geom(page)["panel"], fs()
    page.click("#clFontUp"); page.click("#clFontUp")
    assert fs() > base * 1.25
    assert geom(page)["panel"] == w0                                 # only the text changes
    page.click("#clFontDown")
    mid = fs(); assert base < mid < base * 1.25
    page.reload(); wait_case(page, CASE)
    assert abs(fs() - mid) < 0.01
    for _ in range(6): page.click("#clFontDown") if page.locator("#clFontDown").is_enabled() else None
    assert page.locator("#clFontDown").is_disabled() and fs() < base
    assert not page.errors

def test_slice_canvases_redraw_after_panel_resize(page, web_url):
    open_viewer(page, web_url)
    sig = lambda: page.evaluate("""() => ['cAx', 'cCo', 'cSa'].map((id) => { const c = document.getElementById(id); return [c.getBoundingClientRect().width, c.width, c.height]; })""")
    s0 = sig()
    drag(page, -200)
    page.wait_for_function("() => document.getElementById('right').getBoundingClientRect().width > 500")
    page.wait_for_timeout(300)
    s1 = sig()
    assert s1 != s0 and all(a[0] > 0 for a in s1)
    painted = page.evaluate("""() => ['cAx', 'cCo', 'cSa'].map((id) => { const c = document.getElementById(id), d = c.getContext('2d').getImageData(0, 0, c.width, c.height).data;
        let n = 0; for (let i = 0; i < d.length; i += 4) if (d[i] + d[i + 1] + d[i + 2] > 30) n++; return n; })""")
    assert all(n > 100 for n in painted)
    assert not page.errors
