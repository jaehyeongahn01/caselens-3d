"""Real browser <-> real backend: a command posted to the backend changes the viewer state (ReMIND-013_pre)."""
import socket, subprocess, sys, time, urllib.request, json, asyncio
from pathlib import Path
import httpx, pytest
from .conftest import wait_case
ROOT = Path(__file__).resolve().parents[2]

def _free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0)); return s.getsockname()[1]

@pytest.fixture
def backend():
    port = _free_port()
    proc = subprocess.Popen([sys.executable, "-m", "caselens_server", "--port", str(port)], cwd=ROOT,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    base = f"http://127.0.0.1:{port}"
    for _ in range(100):
        try:
            urllib.request.urlopen(base + "/api/health", timeout=0.5); break
        except OSError:
            time.sleep(0.1)
    yield base
    proc.terminate(); proc.wait()

def post(base, name, args=None, path="/api/viewer/command"):
    body = {"name": name, "args": args or {}} if path.endswith("command") else name
    return httpx.post(base + path, json=body, timeout=20, headers={"Origin": base})

def wait_bridge(pg, timeout=30000):
    pg.wait_for_function("() => window.CaseLensBridge && window.CaseLensBridge.status.connected", timeout=timeout)

def page_state(pg):
    return pg.evaluate("() => window.CaseLens.getState()")

def open_viewer(page, base, case="ReMIND-013_pre"):
    page.goto(base + "/?case=" + case)
    wait_case(page, case)
    wait_bridge(page)
    for _ in range(100):                        # the hello is sent after the socket opens
        if httpx.get(base + "/api/health").json()["viewer_connected"]:
            r = httpx.get(base + "/api/viewer/state")      # the cache is filled by the hello and the debounced state push
            if r.status_code == 200 and (r.json().get("case") or {}).get("id") == case: return
        time.sleep(0.1)
    raise AssertionError("viewer never registered")

def test_commands_change_viewer_state(page, backend):
    open_viewer(page, backend)
    s0 = page_state(page)
    assert httpx.get(backend + "/api/viewer/state").json()["case"]["id"] == "ReMIND-013_pre"
    assert any(c["case_id"] == "ReMIND-013_pre" for c in httpx.get(backend + "/api/cases").json())
    tumor = [k for k, v in s0["structures"].items() if v["volume_ml"]][-1]

    def run(name, args=None):
        r = post(backend, name, args); assert r.status_code == 200, r.text
        j = r.json(); assert j["ok"], j
        assert j["verified"], j["mismatches"]
        assert j["state"] == page.evaluate("() => window.CaseLens.getState().viewers.left") and j["viewer"] == "left"          # reply state is the target (active) panel's schema-1 state
        return j["state"]

    assert run("set_camera_view", {"view": "front"})["camera"]["preset"] == "front"
    mods = [m["canonical"] for m in s0["available_modalities"]]
    other = [m for m in mods if m != s0["modality"]][0]
    assert run("set_modality", {"modality": other})["modality"] == other
    assert run("set_brain_opacity", {"value": 0.4})["brain"]["opacity"] == 0.4
    assert run("hide_structure", {"structure": tumor})["structures"][tumor]["visible"] is False
    assert run("show_structure", {"structure": tumor})["structures"][tumor]["visible"] is True
    assert run("highlight_segmentation", {"structure": tumor})["highlight"] == tumor
    st = run("focus_tumor")
    assert st["cursor"]["structure_at_cursor"] is not None
    dims = page.evaluate("() => window.NP.C.dims")
    assert run("set_slice_position", {"vox": [3, 4, 5]})["cursor"]["vox"] == [3, 4, 5]
    assert run("set_slice_position", {"mm": s0["target_mm"]})["cursor"]["vox"] != [3, 4, 5]
    assert run("show_structure", {"structure": "head"})["head"]["visible"] is True
    st = run("reset_view")
    assert st["highlight"] is None and st["camera"]["preset"] == "home" and st["head"]["visible"] is False
    # viewer-side rejection is relayed with its code; the page is unchanged
    before = page_state(page)
    r = post(backend, "set_slice_position", {"vox": [dims[0], 0, 0]}).json()
    assert r["ok"] is False and r["error"]["code"] == "out_of_range" and r["verified"] is False
    assert page_state(page) == before
    # backend allow-list: rejected before reaching the page
    for bad in [("t1ce_hack", {}), ("set_brain_opacity", {"value": 0.9}), ("load_case", {"case_id": "ReMIND-013_intra"})]:
        assert post(backend, *bad).status_code == 422
    assert page_state(page) == before
    assert page.errors == []

def test_load_case_intra_and_busy_and_unavailable(page, backend):
    open_viewer(page, backend)
    from concurrent.futures import ThreadPoolExecutor
    def race():
        with httpx.Client(base_url=backend, headers={"Origin": backend}, timeout=30) as c, ThreadPoolExecutor(1) as ex:
            load = ex.submit(c.post, "/api/viewer/load_case", json={"case_id": "ReMIND-013_intra"})
            codes = []
            for _ in range(40):                     # fire commands while the case loads
                r = c.post("/api/viewer/command", json={"name": "set_camera_view", "args": {"view": "left"}})
                if r.status_code == 200 and r.json()["error"]: codes.append(r.json()["error"]["code"])
                if load.done(): break
                time.sleep(0.02)
            return load.result().json(), codes
    res, codes = race()
    assert res["ok"] and res["state"]["case"]["id"] == "ReMIND-013_intra"
    assert "busy" in codes, codes
    r = post(backend, "set_modality", {"modality": "t1ce"}).json()
    assert r["ok"] is False and r["error"]["code"] == "unavailable"
    assert httpx.post(backend + "/api/viewer/load_case", json={"case_id": "nope"}, timeout=20).json()["error"]["code"] == "invalid_args"
    assert page.errors == []

def test_evil_origin_is_refused(page, backend):
    open_viewer(page, backend)
    port = backend.rsplit(":", 1)[1]
    ws = f"ws://127.0.0.1:{port}/ws/viewer"
    from websockets.sync.client import connect
    for hdr in [{"Origin": "http://evil.example"}, {}]:
        with pytest.raises(Exception):
            with connect(ws, additional_headers=hdr) as c:
                c.send(json.dumps({"type": "hello", "state": {}})); c.recv(timeout=2)
    assert httpx.post(backend + "/api/viewer/command", json={"name": "reset_view", "args": {}}, headers={"Origin": "http://evil.example"}).status_code == 403
    # the connected page is unaffected
    assert post(backend, "reset_view").json()["ok"]

def test_polling_fallback(page, backend):
    # block the WebSocket in the page so the bridge falls back to HTTP polling
    page.add_init_script("window.WebSocket = function () { throw new Error('ws blocked'); };")
    page.goto(backend + "/?case=ReMIND-013_pre"); wait_case(page, "ReMIND-013_pre")
    page.wait_for_function("() => window.CaseLensBridge && window.CaseLensBridge.status.transport === 'poll' && window.CaseLensBridge.status.connected", timeout=30000)
    r = post(backend, "set_camera_view", {"view": "top"}).json()
    assert r["ok"] and r["verified"] and page_state(page)["camera"]["preset"] == "top"
    assert httpx.get(backend + "/api/health").json()["transport"] == "poll"

def test_static_viewer_without_backend_stays_quiet(page, web_url):
    page.goto(web_url + "index.html?case=ReMIND-013_pre"); wait_case(page, "ReMIND-013_pre")
    time.sleep(1.0)
    assert page.evaluate("() => window.CaseLensBridge.status.connected") is False
    assert page.errors == []

def test_bridge_reconnects_after_backend_restart(page):
    port = _free_port()
    def start():
        p = subprocess.Popen([sys.executable, "-m", "caselens_server", "--port", str(port)], cwd=ROOT,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(100):
            try:
                urllib.request.urlopen(f"http://127.0.0.1:{port}/api/health", timeout=0.5); return p
            except OSError:
                time.sleep(0.1)
        raise AssertionError("backend did not start")
    base = f"http://127.0.0.1:{port}"
    proc = start()
    try:
        open_viewer(page, base)
        proc.terminate(); proc.wait()
        page.wait_for_function("() => !window.CaseLensBridge.status.connected", timeout=10000)
        proc = start()
        wait_bridge(page, 30000)
        for _ in range(100):
            if httpx.get(base + "/api/health").json()["viewer_connected"]: break
            time.sleep(0.1)
        assert post(base, "set_camera_view", {"view": "right"}).json()["verified"] is True
    finally:
        proc.terminate(); proc.wait()
