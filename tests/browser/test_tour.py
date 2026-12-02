"""Guided tour: first visit only, navigation, keyboard, help rerun, highlight follows layout changes, no chat calls."""
import json
from pathlib import Path
from .conftest import wait_case
CASE = "ReMIND-013_pre"
KEY = "cl.tour.v1"
STEP_IDS = ["case", "view3d", "slices", "copilot", "sources"]
SHOTS = Path(__file__).resolve().parents[2] / ".agents" / "tasks" / "caselens-build" / "landing-tour"
# Same candidate order as tour.js (first visible wins); step 1 falls back to the tab bar when the sidebar is hidden.
# The last matching element is used for the evidence/cite selectors.
TARGETS = [["#left .pick", "#tabbar"], ["#workspace .pane.active .p-view"], ["#workspace .pane.active .p-slicesCard"],
           ["#clSugChips:not([hidden])", "#clChatLog .sugs", "#right .inrow"], ["#clChatLog .evid", "#clChatLog button.cite", "#clChatLog"]]
DIFF_JS = """([i, lists]) => {
  const vis = (e) => { if (!e) return false; const r = e.getBoundingClientRect(); return r.width >= 2 && r.height >= 2 && getComputedStyle(e).visibility !== 'hidden'; };
  let el = null;
  for (const s of lists[i]) {
    const all = document.querySelectorAll(s), f = all.length ? all[all.length - 1] : null;
    if (vis(f)) { el = f; break; }
  }
  if (!el) return null;
  const t = el.getBoundingClientRect(), h = document.querySelector('#clTour .tour-hole').getBoundingClientRect();
  return Math.max(Math.abs(h.left - (t.left - 6)), Math.abs(h.top - (t.top - 6)), Math.abs(h.width - (t.width + 12)), Math.abs(h.height - (t.height + 12)));
}"""
def open_ws(pg, web_url, case=CASE):
    pg.goto(web_url + "index.html?case=" + case)
    wait_case(pg, case)
def tour_open(pg):
    return pg.evaluate("() => { const t = document.getElementById('clTour'); return !!t && t.style.display !== 'none'; }")
def wait_tour(pg):
    pg.wait_for_function("() => { const t = document.getElementById('clTour'); return !!t && t.style.display !== 'none'; }", timeout=10000)
def prog(pg):
    return pg.locator("#clTour .tour-prog").inner_text()
def flag(pg):
    return json.loads(pg.evaluate("(k) => localStorage.getItem(k)", KEY) or "null")
def aligned(pg, i):
    pg.wait_for_function("(a) => { const d = (" + DIFF_JS + ")(a); return d !== null && d <= 1.01; }", arg=[i, TARGETS], timeout=5000)
def go_to_step(pg, n):
    for _ in range(6):
        if pg.locator("#clTour").get_attribute("data-step") == STEP_IDS[n]:
            return
        pg.click("#clTour [data-a=next]")
def start(pg):
    pg.evaluate("() => window.CaseTour.start()"); wait_tour(pg)
def stop(pg):
    pg.evaluate("() => window.CaseTour.stop()")
def split(pg):
    pg.click("#splitBtn"); pg.wait_for_function("() => document.getElementById('workspace').classList.contains('split')")
def test_first_visit_shows_tour_once_and_skip_saves_flag(fresh_page, web_url):
    pg = fresh_page
    open_ws(pg, web_url); wait_tour(pg)
    assert prog(pg) == "1 / 5" and flag(pg) is None
    pg.reload(); wait_case(pg, CASE); wait_tour(pg)               # not finished yet: it shows again
    pg.click("#clTour [data-a=skip]")
    assert not tour_open(pg) and flag(pg)["state"] == "skipped" and flag(pg)["v"] == 1
    pg.reload(); wait_case(pg, CASE); pg.wait_for_timeout(1200)
    assert not tour_open(pg)
def test_finish_saves_flag_and_version_bump_shows_again(fresh_page, web_url):
    pg = fresh_page
    open_ws(pg, web_url); wait_tour(pg)
    for _ in range(4):
        pg.click("#clTour [data-a=next]")
    assert prog(pg) == "5 / 5" and pg.inner_text("#clTour [data-a=next]") == "완료"
    pg.click("#clTour [data-a=next]")
    assert not tour_open(pg) and flag(pg)["state"] == "done"
    pg.evaluate("(k) => localStorage.setItem(k, JSON.stringify({v: 0, state: 'done'}))", KEY)
    pg.reload(); wait_case(pg, CASE); wait_tour(pg)
def test_next_prev_highlight_and_keyboard(fresh_page, web_url):
    pg = fresh_page
    open_ws(pg, web_url); wait_tour(pg)
    assert pg.locator("#clTour [data-a=prev]").is_disabled()
    for i in range(5):
        assert prog(pg) == f"{i + 1} / 5"
        aligned(pg, i)
        if i < 4: pg.click("#clTour [data-a=next]")
    for i in (3, 2, 1, 0):
        pg.click("#clTour [data-a=prev]"); assert prog(pg) == f"{i + 1} / 5"; aligned(pg, i)
    pg.keyboard.press("ArrowRight"); assert prog(pg) == "2 / 5"
    pg.keyboard.press("ArrowLeft"); assert prog(pg) == "1 / 5"
    assert pg.evaluate("() => document.getElementById('clTour').contains(document.activeElement)")
    for _ in range(6):
        pg.keyboard.press("Tab")
        assert pg.evaluate("() => document.getElementById('clTour').contains(document.activeElement)")
    pg.keyboard.press("Escape")
    assert not tour_open(pg) and flag(pg)["state"] == "skipped"
    assert pg.evaluate("() => document.activeElement && document.activeElement.id") == "helpBtn"
def test_help_button_reruns_tour_even_when_seen(page, web_url):          # `page` has the seen flag preset
    open_ws(page, web_url); page.wait_for_timeout(800)
    assert not tour_open(page)
    page.click("#helpBtn"); assert page.locator("#helpPop").evaluate("e => e.classList.contains('open')")
    page.click("#helpTour"); wait_tour(page)
    assert prog(page) == "1 / 5"
    assert not page.locator("#helpPop").evaluate("e => e.classList.contains('open')")
    assert page.get_attribute("#helpBtn", "aria-expanded") == "false"
    assert flag(page)["v"] == 99                                         # a rerun does not touch the stored flag
    page.keyboard.press("Escape"); assert not tour_open(page)
def test_highlight_follows_resize_and_copilot_changes(page, web_url):
    open_ws(page, web_url); start(page)
    go_to_step(page, 1); aligned(page, 1)
    page.set_viewport_size({"width": 1150, "height": 800}); aligned(page, 1)
    go_to_step(page, 2); aligned(page, 2)
    page.set_viewport_size({"width": 1500, "height": 900}); aligned(page, 2)
    go_to_step(page, 3); aligned(page, 3)
    page.evaluate("() => document.getElementById('clFontUp').click()"); aligned(page, 3)   # clicks are swallowed by the overlay for users; script click still works
    stop(page)
    b = page.locator("#clResize").bounding_box()                          # Copilot width drag
    page.mouse.move(b["x"] + 2, b["y"] + 200); page.mouse.down(); page.mouse.move(b["x"] - 120, b["y"] + 200, steps=5); page.mouse.up()
    start(page); go_to_step(page, 3); aligned(page, 3)
    page.evaluate("() => { document.getElementById('left').scrollTop = 40; }"); aligned(page, 3)
def test_highlight_follows_split_maximize_and_sidebar(page, web_url):
    open_ws(page, web_url); split(page); start(page)
    aligned(page, 0)                                                      # sidebar collapsed by the split: falls back to the tab bar
    assert page.evaluate("() => { const r = document.querySelector('#clTour .tour-hole').getBoundingClientRect(), t = document.getElementById('tabbar').getBoundingClientRect(); return Math.abs(r.top - (t.top - 6)) < 1.5; }")
    go_to_step(page, 1); aligned(page, 1); go_to_step(page, 2); aligned(page, 2)
    page.set_viewport_size({"width": 1250, "height": 850}); aligned(page, 2)
    page.evaluate("() => window.CaseWorkspace.setRatio(0.35)"); page.wait_for_timeout(300); aligned(page, 2)
    page.evaluate("() => window.CaseWorkspace.maximize('right')"); page.wait_for_timeout(300); aligned(page, 2)
    page.evaluate("() => window.CaseWorkspace.maximize(null)"); page.wait_for_timeout(300); aligned(page, 2)
    stop(page)
    page.click("#sideBtn"); start(page); aligned(page, 0)                 # sidebar opened again: the pick card is highlighted
    assert page.evaluate("() => { const r = document.querySelector('#clTour .tour-hole').getBoundingClientRect(), t = document.querySelector('#left .pick').getBoundingClientRect(); return Math.abs(r.top - (t.top - 6)) < 1.5; }")
def test_tour_makes_no_api_or_websocket_calls_and_ignores_clicks(fresh_page, web_url):
    pg = fresh_page
    api, ws = [], []
    pg.on("request", lambda r: "/api/" in r.url and api.append(r.url))
    pg.on("websocket", lambda w: ws.append(w.url))
    open_ws(pg, web_url); wait_tour(pg)
    base = len(api)
    go_to_step(pg, 3)
    b = pg.locator("#clTour .tour-hole").bounding_box()
    pg.mouse.click(b["x"] + 10, b["y"] + 10)                             # a click on the highlighted area is swallowed by the overlay
    go_to_step(pg, 4); pg.click("#clTour [data-a=next]")
    assert len(api) == base and ws == []
    assert pg.locator("#clChatLog .evid").count() == 0
def test_sources_step_example_then_real_card(fresh_page, web_url):
    pg = fresh_page
    open_ws(pg, web_url); wait_tour(pg); go_to_step(pg, 4)
    assert "예시" in pg.inner_text("#clTour .tour-pop") and pg.locator("#clChatLog .evid").count() == 0   # nothing injected into the log
    pg.evaluate("() => { const d = document.createElement('div'); d.className = 'evid'; d.textContent = 'x'; d.style.height = '40px'; document.getElementById('clChatLog').appendChild(d); }")
    pg.click("#clTour [data-a=prev]"); pg.click("#clTour [data-a=next]")
    aligned(pg, 4)
    assert "예시" not in pg.inner_text("#clTour .tour-pop")
def test_screenshots(fresh_page, web_url):
    SHOTS.mkdir(parents=True, exist_ok=True)
    pg = fresh_page
    open_ws(pg, web_url); wait_tour(pg); pg.wait_for_timeout(500)
    for n in range(5):
        pg.screenshot(path=str(SHOTS / f"tour-single-{n + 1}.png"))
        if n < 4: pg.click("#clTour [data-a=next]"); pg.wait_for_timeout(300)
    pg.keyboard.press("Escape")
    split(pg); start(pg); pg.wait_for_timeout(500)
    for n in range(5):
        pg.screenshot(path=str(SHOTS / f"tour-split-{n + 1}.png"))
        if n < 4: pg.click("#clTour [data-a=next]"); pg.wait_for_timeout(300)
    assert not pg.errors
