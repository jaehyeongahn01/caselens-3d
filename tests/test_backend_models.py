"""Allow-list models, verify(), Origin/Host checks and hub behaviour (live uvicorn + websockets fake viewer)."""
import asyncio, json, socket, threading, time
import httpx, pytest, uvicorn
from pydantic import ValidationError
from websockets.asyncio.client import connect
from caselens_server.models import ALLOWED_COMMANDS, command_adapter, to_wire
from caselens_server.server import create_app
from caselens_server.verify import verify

def arun(coro):
    """Run a coroutine in its own thread: a Playwright session elsewhere in the suite may leave a loop running in this one."""
    box = {}
    def work():
        try: box["v"] = asyncio.run(coro)
        except BaseException as e: box["e"] = e
    t = threading.Thread(target=work); t.start(); t.join()
    if "e" in box: raise box["e"]
    return box.get("v")

VALID = {
    "focus_tumor": {}, "set_camera_view": {"view": "front"}, "set_modality": {"modality": "t1c"},
    "set_slice_position": {"vox": [1, 2, 3]}, "highlight_segmentation": {"structure": "tumor"},
    "set_brain_opacity": {"value": 0.3}, "show_structure": {"structure": "head"},
    "hide_structure": {"structure": "brain"}, "reset_view": {},
}

def test_all_nine_commands_accepted():
    assert set(VALID) == set(ALLOWED_COMMANDS)
    for name, args in VALID.items():
        assert command_adapter.validate_python({"name": name, "args": args}).name == name
    assert to_wire(command_adapter.validate_python({"name": "focus_tumor"})) == {"name": "focus_tumor", "args": {}, "viewer": "active"}
    assert to_wire(command_adapter.validate_python({"name": "set_slice_position", "args": {"mm": [1.0, 2.0, 3.0]}}))["args"] == {"mm": (1.0, 2.0, 3.0)}

@pytest.mark.parametrize("cmd", [
    {"name": "load_case", "args": {"case_id": "x"}},               # internal command is not allow-listed
    {"name": "delete_everything", "args": {}},
    {"name": "__proto__", "args": {}},
    {"name": "reset_view", "args": {"x": 1}},                       # extra arg key
    {"name": "reset_view", "args": {}, "extra": 1},                 # extra top-level key
    {"name": "set_camera_view", "args": {"view": "up"}},
    {"name": "set_camera_view", "args": {}},
    {"name": "set_brain_opacity", "args": {"value": 0.9}},
    {"name": "set_brain_opacity", "args": {"value": 0.02}},
    {"name": "set_brain_opacity", "args": {"value": float("nan")}},
    {"name": "set_brain_opacity", "args": {"value": "0.3"}},
    {"name": "set_brain_opacity", "args": {"value": True}},
    {"name": "set_slice_position", "args": {}},
    {"name": "set_slice_position", "args": {"mm": [0, 0, 0], "vox": [0, 0, 0]}},
    {"name": "set_slice_position", "args": {"vox": [-1, 0, 0]}},
    {"name": "set_slice_position", "args": {"vox": [0.5, 0, 0]}},
    {"name": "set_slice_position", "args": {"mm": [0, 0]}},
    {"name": "set_slice_position", "args": {"mm": [1e9, 0, 0]}},
    {"name": "show_structure", "args": {"structure": "<img src=x>"}},
    {"name": "show_structure", "args": {"structure": "__proto__"}},
    {"name": "set_modality", "args": {"modality": "t1ce; drop"}},
    {"name": "focus_tumor", "args": {"mode": "A" * 40}},
    {"args": {}},
])
def test_rejected(cmd):
    with pytest.raises(ValidationError):
        command_adapter.validate_python(cmd)

def test_verify():
    st = {"modality": "t1ce", "brain": {"visible": True, "opacity": 0.3}, "head": {"visible": False},
          "structures": {"tumor": {"visible": True}}, "highlight": "tumor", "camera": {"preset": "front"},
          "cursor": {"vox": [1, 2, 3], "mm": [10, 10, 10]}}
    assert verify("set_modality", {"modality": "t1c"}, st) == []
    assert verify("set_modality", {"modality": "flair"}, st)
    assert verify("show_structure", {"structure": "tumor"}, st) == []
    assert verify("hide_structure", {"structure": "tumor"}, st)
    assert verify("hide_structure", {"structure": "head"}, st) == []
    assert verify("set_brain_opacity", {"value": 0.305}, st) == []
    assert verify("set_brain_opacity", {"value": 0.4}, st)
    assert verify("set_slice_position", {"vox": [1, 2, 3]}, st) == []
    assert verify("set_slice_position", {"mm": [10.4, 9.7, 10]}, st) == []
    assert verify("set_slice_position", {"mm": [20, 10, 10]}, st)
    assert verify("set_camera_view", {"view": "back"}, st)
    assert verify("highlight_segmentation", {"structure": "tumor"}, st) == []
    assert verify("reset_view", {}, st)
    assert verify("show_structure", {"structure": "tumor"}, {}) != []      # malformed state is a mismatch, not a crash

# ---- live server ----
@pytest.fixture
def live(tmp_path):
    (tmp_path / "data").mkdir()
    (tmp_path / "index.html").write_text("<html></html>")
    (tmp_path / "data" / "cases.js").write_text('window.NP_CASES=["A"];window.NP_CASE_INDEX={"A": {"dataset": "x", "patient_id": "P", "timepoint": "pre", "title": "T"}};')
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(create_app(port, tmp_path), host="127.0.0.1", port=port, log_level="error"))
    t = threading.Thread(target=server.run, daemon=True); t.start()
    for _ in range(100):
        if server.started: break
        time.sleep(0.05)
    yield port
    server.should_exit = True; t.join(5)

STATE = {"schema": 1, "modality": "t1ce", "brain": {"visible": True, "opacity": 0.12}, "head": {"present": True, "visible": False},
         "structures": {"tumor": {"visible": True}}, "highlight": None, "camera": {"preset": "home"}, "cursor": {"vox": [0, 0, 0], "mm": [0, 0, 0]}}

def origin(port): return {"Origin": f"http://127.0.0.1:{port}"}

async def fake_viewer(port, handler, ready):
    async with connect(f"ws://127.0.0.1:{port}/ws/viewer", additional_headers=origin(port)) as ws:
        await ws.send(json.dumps({"type": "hello", "viewer_id": "fake", "state": STATE}))
        ready.set()
        async for raw in ws:
            msg = json.loads(raw)
            rep = handler(msg)
            if rep is not None:
                await ws.send(json.dumps(rep))

async def with_viewer(port, handler, body):
    ready = asyncio.Event()
    task = asyncio.create_task(fake_viewer(port, handler, ready))
    await asyncio.wait_for(ready.wait(), 5)
    await asyncio.sleep(0.1)
    try:
        async with httpx.AsyncClient(base_url=f"http://127.0.0.1:{port}", headers=origin(port)) as c:
            return await body(c)
    finally:
        task.cancel()

def echo(msg, **over):
    st = json.loads(json.dumps(STATE))
    if msg["name"] == "set_modality": st["modality"] = {"t1c": "t1ce"}.get(msg["args"]["modality"].lower(), msg["args"]["modality"].lower())
    st.update(over)
    return {"type": "reply", "id": msg["id"], "ok": True, "error": None, "state": st}

def test_no_viewer_gives_409(live):
    r = httpx.post(f"http://127.0.0.1:{live}/api/viewer/command", json={"name": "reset_view", "args": {}}, headers=origin(live))
    assert r.status_code == 409
    assert httpx.get(f"http://127.0.0.1:{live}/api/viewer/state").status_code == 409

def test_422_for_bad_commands_over_http(live):
    base = f"http://127.0.0.1:{live}"
    for body in [{"name": "nope", "args": {}}, {"name": "set_brain_opacity", "args": {"value": 0.9}},
                 {"name": "reset_view", "args": {"x": 1}}, {"name": "load_case", "args": {"case_id": "A"}}]:
        assert httpx.post(base + "/api/viewer/command", json=body).status_code == 422, body

def test_origin_and_host_checks(live):
    base = f"http://127.0.0.1:{live}"
    assert httpx.get(base + "/api/health").status_code == 200
    assert httpx.get(base + "/api/health", headers={"Origin": "http://evil.example"}).status_code == 403
    assert httpx.post(base + "/api/viewer/command", json={"name": "reset_view", "args": {}}, headers={"Origin": "http://evil.example"}).status_code == 403
    assert httpx.get(base + "/api/health", headers={"Host": "evil.example"}).status_code == 403
    assert httpx.get(base + "/api/health", headers={"X": "1"}).headers["x-caselens-backend"] == "1"
    async def go(headers):
        async with connect(f"ws://127.0.0.1:{live}/ws/viewer", additional_headers=headers) as ws:
            await ws.send(json.dumps({"type": "hello", "state": {}}))
            await asyncio.wait_for(ws.recv(), 2)
    for h in [{"Origin": "http://evil.example"}, {}, {"Origin": "http://127.0.0.1:1"}]:
        with pytest.raises(Exception):
            arun(go(h))
    assert httpx.get(base + "/api/health").json()["viewer_connected"] is False

def test_roundtrip_verified_and_mismatch_and_viewer_error(live):
    async def body(c):
        r = await c.post("/api/viewer/command", json={"name": "set_modality", "args": {"modality": "T1c"}})
        assert r.status_code == 200 and r.json()["ok"] and r.json()["verified"] and r.json()["mismatches"] == []
        r = await c.post("/api/viewer/command", json={"name": "set_camera_view", "args": {"view": "back"}})   # echo keeps preset home
        j = r.json(); assert j["ok"] and j["verified"] is False and j["mismatches"]
        assert (await c.get("/api/viewer/state")).json()["modality"] == "t1ce"
        assert (await c.get("/api/health")).json()["transport"] == "ws"
        r = await c.post("/api/viewer/load_case", json={"case_id": "A"})
        assert r.json()["error"]["code"] == "unavailable" and r.json()["verified"] is False
        return True
    def h(msg):
        if msg["name"] == "load_case":
            return {"type": "reply", "id": msg["id"], "ok": False, "error": {"code": "unavailable", "message": "no"}, "state": STATE}
        return echo(msg)
    assert arun(with_viewer(live, h, body))

def test_timeout_gives_504(live):     # the hub waits the full 5 s command timeout
    monkeypatch.setattr(hubmod.Hub.send_command, "__defaults__", ("x",), raising=False) if False else None
    async def body(c):
        return (await c.post("/api/viewer/command", json={"name": "reset_view", "args": {}}, timeout=10)).status_code
    t0 = time.time()
    assert arun(with_viewer(live, lambda m: None, body)) == 504
    assert time.time() - t0 < 8

def test_viewer_disconnect_clears_connection(live):
    async def body(c):
        return None
    arun(with_viewer(live, lambda m: None, body))
    time.sleep(0.3)
    assert httpx.get(f"http://127.0.0.1:{live}/api/health").json()["viewer_connected"] is False

def test_poll_fallback(live):
    base = f"http://127.0.0.1:{live}"
    async def go():
        async with httpx.AsyncClient(base_url=base, headers=origin(live), timeout=10) as c:
            assert (await c.get("/api/viewer/poll")).status_code == 204
            post = asyncio.create_task(c.post("/api/viewer/command", json={"name": "reset_view", "args": {}}))
            msg = (await c.get("/api/viewer/poll")).json()
            assert msg["type"] == "command" and msg["name"] == "reset_view"
            await c.post("/api/viewer/reply", json={"type": "reply", "id": msg["id"], "ok": True, "error": None, "state": STATE})
            return (await post).json()
    assert arun(go())["ok"] is True
