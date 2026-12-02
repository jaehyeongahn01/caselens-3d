"""Stage 1: case tabs (open / switch / close / reload restore / limit) on the single viewer, and the snapshot round trip."""
import json
from .conftest import wait_case
A, B, Cc = "ReMIND-013_pre", "ReMIND-066_intra", "ReMIND-110_pre"
def ws(pg, expr):
    return pg.evaluate(expr)
def settle(pg, name):
    wait_case(pg, name)
    pg.wait_for_function("(n) => window.CaseWorkspace.ready && window.CaseWorkspace.tabs.find(t => t.id === window.CaseWorkspace.active).caseId === n", arg=name)
def add(pg, name):
    pg.click("#tabAdd"); pg.click(f'#tabMenu button[data-case="{name}"]'); settle(pg, name)
def tab(pg, name):
    pg.click(f'.ctab:has-text("{name}") .tsel'); settle(pg, name)
def st(pg):
    return pg.evaluate("() => window.CaseLens.getState()")
def start(pg, web_url):
    pg.goto(web_url + "index.html?case=" + A); settle(pg, A)
def test_open_three_tabs_switch_restores_state_and_case_id(page, web_url):
    start(page, web_url)
    page.evaluate("""async () => { await window.CaseLens.execute({id:'a', name:'set_modality', args:{modality:'flair'}});
      await window.CaseLens.execute({id:'b', name:'set_camera_view', args:{view:'top'}});
      await window.CaseLens.execute({id:'c', name:'hide_structure', args:{structure:'brain'}}); }""")
    sa = st(page)
    add(page, B); add(page, Cc)
    assert page.locator(".ctab").count() == 3 and st(page)["case"]["id"] == Cc
    page.evaluate("() => window.CaseLens.execute({id:'d', name:'set_modality', args:{modality:'t2'}})")
    sc = st(page)
    tab(page, A)
    a2 = st(page)
    assert a2["case"]["id"] == A and a2["modality"] == "flair" and a2["brain"]["visible"] is False
    assert a2["camera"] == sa["camera"] and a2["cursor"]["mm"] == sa["cursor"]["mm"]
    tab(page, Cc)
    c2 = st(page)
    assert c2["modality"] == "t2" and c2["camera"] == sc["camera"] and c2["brain"] == sc["brain"]
    assert page.errors == []
def test_close_tab_activates_neighbor_and_releases_decoded_case(page, web_url):
    start(page, web_url); add(page, B); add(page, Cc)
    assert "ReMIND-066_intra" in page.evaluate("window.NP.cache.keys()")
    page.click('.ctab:has-text("ReMIND-066_intra") .tx')                 # inactive tab: its decoded copy is released
    page.wait_for_function("() => !window.NP.cache.keys().includes('ReMIND-066_intra')")
    assert page.locator(".ctab").count() == 2 and st(page)["case"]["id"] == Cc
    page.click('.ctab:has-text("ReMIND-110_pre") .tx')                   # active tab: neighbor becomes active
    settle(page, A)
    assert page.locator(".ctab").count() == 1 and page.locator(".ctab .tx").count() == 0
    assert "ReMIND-110_pre" not in page.evaluate("window.NP.cache.keys()")
    assert page.errors == []
def test_reload_restores_tabs_active_and_view_state(page, web_url):
    start(page, web_url); add(page, B)
    page.evaluate("""async () => { await window.CaseLens.execute({id:'a', name:'set_modality', args:{modality:'t1'}});
      await window.CaseLens.execute({id:'b', name:'set_camera_view', args:{view:'left'}}); }""")
    before = st(page)
    page.reload(); settle(page, B)
    assert [t["caseId"] for t in ws(page, "window.CaseWorkspace.tabs")] == [A, B]
    after = st(page)
    assert after["modality"] == "t1" and after["camera"] == before["camera"]
    assert json.loads(page.evaluate("sessionStorage.getItem('cl_workspace')"))["v"] == 1
    tab(page, A)
    assert st(page)["case"]["id"] == A
def test_ninth_tab_refused(page, web_url):
    start(page, web_url)
    for n in range(2, 9):
        page.click("#tabAdd"); page.click(f'#tabMenu button[data-case="{B}"]')
        page.wait_for_function("(n) => window.CaseWorkspace.tabs.length === n", arg=n)
        settle(page, B)
    assert page.locator(".ctab").count() == 8
    page.click("#tabAdd")
    assert page.locator(".ctab").count() == 8 and page.locator("#tabMenu").is_hidden()
    assert "8" in page.inner_text("#tabMsg")
    assert ws(page, "window.CaseWorkspace.open('ReMIND-110_pre')") is False
    assert page.locator(".ctab").count() == 8
def test_case_change_from_sidebar_follows_active_tab_and_braTS_hidden(page, web_url):
    start(page, web_url); add(page, B)
    page.select_option("#caseSel", Cc); settle(page, Cc)
    assert [t["caseId"] for t in ws(page, "window.CaseWorkspace.tabs")] == [A, Cc]
    page.click("#tabAdd")
    assert page.locator('#tabMenu button[data-case^="BraTS"]').count() == 0
    assert page.locator('#tabMenu button[data-case="ReMIND-013_pre"]').count() == 1
def test_snapshot_serialize_round_trip(page, web_url):
    start(page, web_url)
    r = page.evaluate("""async () => {
      const L = window.CaseLens, N = window.NP;
      await L.execute({id:'1', name:'set_modality', args:{modality:'flair'}});
      await L.execute({id:'2', name:'set_camera_view', args:{view:'right'}});
      await L.execute({id:'3', name:'set_brain_opacity', args:{value:0.3}});
      await L.execute({id:'4', name:'highlight_segmentation', args:{structure:'tumor'}}).catch(() => 0);
      const s1 = JSON.parse(JSON.stringify(N.snapshot()));
      await L.execute({id:'5', name:'reset_view'});
      const ok = await N.restore(JSON.parse(JSON.stringify(s1)));
      const s2 = N.snapshot();
      const bad = [await N.restore(null), await N.restore({case_id:'nope'}), await N.restore({case_id:'ReMIND-013_pre', camera:{position:[NaN,0,0],target:[0,0,0]}, brain:{on:'x',op:'y'}})];
      return {s1, s2, ok, bad};
    }""")
    rnd = lambda s: {**s, "camera": {**s["camera"], "position": [round(v, 6) for v in s["camera"]["position"]], "target": [round(v, 6) for v in s["camera"]["target"]]}}
    assert r["ok"] is True and rnd(r["s1"]) == rnd(r["s2"])
    assert r["s1"]["case_id"] == A and r["s1"]["modality"] and r["s1"]["camera"]["position"]
    assert r["bad"][:2] == [False, False] and r["bad"][2] is True
    assert page.errors == []
