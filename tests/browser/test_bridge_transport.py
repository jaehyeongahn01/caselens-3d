"""agent_bridge.js transport state machine against the real backend: WS means no polling, fallback and recovery,
visibility idle handling, resync, pagehide cleanup, stale/duplicate commands, per-tab sessions."""
import json, subprocess, sys, time, urllib.request
import httpx
from .conftest import wait_case
from .test_backend_e2e import ROOT, _free_port, backend, open_viewer, page_state, wait_bridge  # noqa: F401  (backend is a fixture)
FAST = "window.CASELENS_BRIDGE_TEST = { wsRetryMin: 400, wsRetrySpread: 200, wsStable: 800 };"
BLOCKABLE_WS = """
window.__blockWS = false;
const RealWS = window.WebSocket;
window.WebSocket = function (u, p) { if (window.__blockWS) throw new Error('ws blocked'); return new RealWS(u, p); };
Object.assign(window.WebSocket, { CONNECTING: 0, OPEN: 1, CLOSING: 2, CLOSED: 3 });
"""
def status(pg):
    return pg.evaluate("() => window.CaseLensBridge.status")
def sid(pg):
    return pg.evaluate("() => window.CaseLensBridge.session")
def rest(base, session, name, args=None, path="/api/viewer/command"):
    body = {"name": name, "args": args or {}} if path.endswith("command") else name
    return httpx.post(base + path, json=body, timeout=20, headers={"Origin": base, "X-CaseLens-Session": session})
def watch(pg, needle):
    seen = []
    pg.on("request", lambda r: needle in r.url and seen.append(r.url))
    return seen
def set_hidden(pg, hidden):
    pg.evaluate("(h) => { Object.defineProperty(document, 'hidden', { configurable: true, get: () => h }); document.dispatchEvent(new Event('visibilitychange')); }", hidden)
def wait_server_state(base, session, pred, timeout=5.0):
    end = time.time() + timeout
    while time.time() < end:
        r = httpx.get(base + "/api/viewer/state", headers={"Origin": base, "X-CaseLens-Session": session})
        if r.status_code == 200 and pred(r.json()): return r.json()
        time.sleep(0.1)
    raise AssertionError("server never saw the expected state")
def test_ws_connected_means_no_polling(page, backend):
    polls = watch(page, "/api/viewer/poll")
    open_viewer(page, backend)
    page.wait_for_timeout(2500)
    s = status(page)
    assert s["transport"] == "ws" and s["state"] == "ws" and s["polls"] == 0 and polls == []
    assert len(s["session"]) == 32
def test_fallback_to_polling_then_recovery_stops_polling(page, backend):
    page.add_init_script(FAST + BLOCKABLE_WS + "window.__blockWS = true;")
    polls = watch(page, "/api/viewer/poll")
    page.goto(backend + "/?case=ReMIND-013_pre"); wait_case(page, "ReMIND-013_pre")
    page.wait_for_function("() => window.CaseLensBridge.status.transport === 'poll' && window.CaseLensBridge.status.connected", timeout=30000)
    assert page.evaluate("() => window.CaseLensBridge.status.state") == "polling" and len(polls) > 0
    r = rest(backend, sid(page), "set_camera_view", {"view": "top"}).json()          # commands work over polling
    assert r["ok"] and page_state(page)["camera"]["preset"] == "top"
    page.evaluate("() => { window.__blockWS = false; }")                              # the WebSocket becomes available again
    page.wait_for_function("() => window.CaseLensBridge.status.transport === 'ws'", timeout=15000)
    page.wait_for_timeout(1500)
    n = len(polls)
    page.wait_for_timeout(2500)
    assert len(polls) == n, "polling continued after the WebSocket recovered"
    assert rest(backend, sid(page), "set_camera_view", {"view": "left"}).json()["verified"] is True
DROPPY_WS = """
window.__dropWS = true;
const RealWS3 = window.WebSocket;
window.WebSocket = class extends RealWS3 { constructor(u, p) { super(u, p); this.addEventListener('open', () => { if (window.__dropWS) setTimeout(() => this.close(), 150); }); } };
"""
def test_ws_that_opens_then_drops_falls_back_to_polling_then_recovers(page, backend):
    page.add_init_script(FAST + DROPPY_WS)
    page.goto(backend + "/?case=ReMIND-013_pre"); wait_case(page, "ReMIND-013_pre")
    page.wait_for_function("() => window.CaseLensBridge.status.polls > 0", timeout=30000)      # three quick drops start polling
    assert rest(backend, sid(page), "set_camera_view", {"view": "top"}).json()["ok"]          # commands still work
    polls = watch(page, "/api/viewer/poll")
    page.evaluate("() => { window.__dropWS = false; }")
    page.wait_for_function("() => window.CaseLensBridge.status.transport === 'ws'", timeout=15000)
    page.wait_for_timeout(2500)
    n = len(polls)
    page.wait_for_timeout(2500)
    assert len(polls) <= n + 0 and status(page)["transport"] == "ws", "polling continued after the WebSocket became stable"
def test_server_restart_resends_hello_and_restores_state(page):
    port = _free_port()
    base = f"http://127.0.0.1:{port}"
    def start():
        p = subprocess.Popen([sys.executable, "-m", "caselens_server", "--port", str(port)], cwd=ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(100):
            try:
                urllib.request.urlopen(base + "/api/health", timeout=0.5); return p
            except OSError:
                time.sleep(0.1)
        raise AssertionError("backend did not start")
    proc = start()
    try:
        open_viewer(page, base)
        s = sid(page)
        proc.terminate(); proc.wait()
        page.wait_for_function("() => !window.CaseLensBridge.status.connected", timeout=10000)
        proc = start()
        wait_bridge(page, 30000)
        wait_server_state(base, s, lambda st: (st.get("case") or {}).get("id") == "ReMIND-013_pre", 15)     # the new server learned the session from hello/state
        assert rest(base, s, "set_camera_view", {"view": "right"}).json()["verified"] is True
    finally:
        proc.terminate(); proc.wait()
def test_hidden_tab_pauses_checks_and_visible_resyncs_immediately(page, backend):
    open_viewer(page, backend)
    s = sid(page)
    set_hidden(page, True)
    assert page.evaluate("() => window.CaseLensBridge.status.state") == "paused"
    page.evaluate("() => window.CaseLens.execute({ name: 'set_brain_opacity', args: { value: 0.33 } })")
    page.wait_for_timeout(2500)                                                                     # the 1 s check is stopped while hidden
    assert httpx.get(backend + "/api/viewer/state", headers={"Origin": backend, "X-CaseLens-Session": s}).json()["brain"]["opacity"] != 0.33
    t0 = time.time()
    set_hidden(page, False)
    wait_server_state(backend, s, lambda st: st["brain"]["opacity"] == 0.33, 1.5)       # pushed at once, not after the next check
    assert time.time() - t0 < 1.5 and page.evaluate("() => window.CaseLensBridge.status.state") == "ws"
def test_hidden_tab_slows_polling_and_visible_wakes_it(page, backend):
    page.add_init_script("window.CASELENS_BRIDGE_TEST = { hiddenPollSleep: 60000, wsRetryMin: 600000, wsRetrySpread: 1000 };" + BLOCKABLE_WS + "window.__blockWS = true;")
    page.goto(backend + "/?case=ReMIND-013_pre"); wait_case(page, "ReMIND-013_pre")
    page.wait_for_function("() => window.CaseLensBridge.status.transport === 'poll' && window.CaseLensBridge.status.connected", timeout=30000)
    set_hidden(page, True)
    page.wait_for_timeout(1500)                                                                     # let the in-flight long poll finish
    polls = watch(page, "/api/viewer/poll")
    page.wait_for_timeout(3000)
    assert len(polls) <= 1
    set_hidden(page, False)
    page.wait_for_timeout(3000)
    assert len(polls) >= 2
def test_pagehide_cleans_up_timers_and_socket(page, backend):
    open_viewer(page, backend)
    reqs = watch(page, "/api/")
    page.evaluate("() => window.dispatchEvent(new Event('pagehide'))")
    for _ in range(50):
        if not httpx.get(backend + "/api/health").json()["viewer_connected"]: break     # the server saw the socket close
        page.wait_for_timeout(100)
    assert httpx.get(backend + "/api/health").json()["viewer_connected"] is False
    assert page.evaluate("() => window.CaseLensBridge.status.state") == "closed"
    n = len(reqs)
    page.evaluate("() => window.CaseLens.execute({ name: 'set_brain_opacity', args: { value: 0.2 } })")
    page.wait_for_timeout(2500)
    assert len(reqs) == n and httpx.get(backend + "/api/health").json()["viewer_connected"] is False
def test_command_for_a_previous_case_is_rejected_as_stale(page, backend):
    open_viewer(page, backend)
    s = sid(page)
    set_hidden(page, True)                                                              # no state push: the server still thinks the old case is open
    r = page.evaluate("() => window.CaseLens.execute({ name: 'load_case', args: { case_id: 'ReMIND-013_intra' } })")
    assert r["ok"] and page_state(page)["case"]["id"] == "ReMIND-013_intra"
    before = page.evaluate("() => window.CaseLensBridge.status.commands")
    res = rest(backend, s, "set_camera_view", {"view": "front"}).json()
    assert res["ok"] is False and res["error"]["code"] == "stale_command"
    assert page.evaluate("() => window.CaseLensBridge.status.commands") == before and page_state(page)["camera"]["preset"] != "front"
    set_hidden(page, False)                                                             # resync tells the server about the new case
    wait_server_state(backend, s, lambda st: st["case"]["id"] == "ReMIND-013_intra", 3)
    assert rest(backend, s, "set_camera_view", {"view": "front"}).json()["ok"] is True
TAMPER = """
window.__tamper = (m) => [m];                     // replaced by the test: maps one incoming command to the messages the bridge sees
const RealWS2 = window.WebSocket;
window.WebSocket = class extends RealWS2 {
  set onmessage(fn) {
    super.onmessage = (ev) => {
      let m; try { m = JSON.parse(ev.data); } catch (e) { return fn.call(this, ev); }
      const outs = m && m.type === 'command' ? window.__tamper(m) : [m];
      for (const o of outs) fn.call(this, { data: JSON.stringify(o) });
    };
  }
};
"""
def _tamper(page, js):
    """Make the page see commands changed by `js` (an arrow function body expression on m returning a list)."""
    page.add_init_script(TAMPER + f"window.__tamper = (m) => {{ {js} }};")
def test_same_command_id_delivered_twice_runs_once(page, backend):
    _tamper(page, "return [m, m];")
    open_viewer(page, backend)
    s = sid(page)
    before = status(page)
    r = rest(backend, s, "set_brain_opacity", {"value": 0.4}).json()
    assert r["ok"] and r["verified"]
    page.wait_for_timeout(500)
    after = status(page)
    assert after["commands"] == before["commands"] + 1 and after["duplicates"] == before["duplicates"] + 1
def test_expired_or_wrong_case_command_is_not_executed(page, backend):
    _tamper(page, "if (window.__mode === 'ttl') m.age_ms = 9000; else m.case_id = 'ReMIND-999_pre'; return [m];")
    open_viewer(page, backend)
    s = sid(page)
    before = status(page)
    for v in ("ttl", "case"):
        page.evaluate("(v) => { window.__mode = v; }", v)
        r = rest(backend, s, "set_camera_view", {"view": "back"}).json()
        assert r["ok"] is False and r["error"]["code"] == "stale_command", v
    after = status(page)
    assert after["commands"] == before["commands"] and after["stale"] == before["stale"] + 2 and page_state(page)["camera"]["preset"] != "back"
def test_two_browser_contexts_are_isolated(page, backend, browser):
    open_viewer(page, backend)
    ctx2 = browser.new_context(viewport={"width": 1200, "height": 800})
    ctx2.add_init_script("localStorage.setItem('cl.tour.v1', JSON.stringify({v:99,state:'done'}))")
    ctx2.add_init_script("localStorage.setItem('cl.tour.v1', JSON.stringify({v:99,state:'done'}))")
    try:
        p2 = ctx2.new_page()
        p2.goto(backend + "/?case=ReMIND-013_pre"); wait_case(p2, "ReMIND-013_pre"); wait_bridge(p2)
        s1, s2 = sid(page), sid(p2)
        assert s1 != s2
        time.sleep(0.5)
        assert rest(backend, s1, "set_camera_view", {"view": "front"}).json()["verified"]
        assert rest(backend, s2, "set_camera_view", {"view": "top"}).json()["verified"]
        assert page_state(page)["camera"]["preset"] == "front" and page_state(p2)["camera"]["preset"] == "top"
        assert status(page)["transport"] == "ws"                                        # the second tab did not disconnect the first
        page.reload(); wait_case(page, "ReMIND-013_pre"); wait_bridge(page)
        assert sid(page) == s1                                                          # a reload keeps the tab's session
    finally:
        ctx2.close()
