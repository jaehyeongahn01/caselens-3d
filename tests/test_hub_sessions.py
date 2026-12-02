"""Session routing: per-tab hubs, command metadata, stale/duplicate handling, per-session chat lock, daily chat cap.
Live uvicorn server + websockets fake viewers (no browser, no AWS)."""
import asyncio, datetime, json, socket, threading, time
import httpx, pytest, uvicorn
from fastapi.testclient import TestClient
from websockets.asyncio.client import connect
from caselens_config import load_settings
from caselens_server import hub as hubmod
from caselens_server.limits import KST, DailyCap
from caselens_server.server import create_app
from test_agent import GOOD, FakeBedrock, StubRetriever, chunk, say, use
from test_backend_models import STATE, arun, origin
def state_for(case):
    st = json.loads(json.dumps(STATE)); st["case"] = {"id": case}
    return st
def serve(app, port):
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="error"))
    t = threading.Thread(target=server.run, daemon=True); t.start()
    for _ in range(100):
        if server.started: break
        time.sleep(0.05)
    return server, t
def web(tmp_path):
    (tmp_path / "data").mkdir(exist_ok=True)
    (tmp_path / "index.html").write_text("<html></html>")
    (tmp_path / "data" / "cases.js").write_text('window.NP_CASES=["A"];window.NP_CASE_INDEX={"A": {}};')
    return tmp_path
def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0)); return s.getsockname()[1]
@pytest.fixture
def make_live(tmp_path):
    started = []
    def make(**kw):
        port = free_port()
        app = create_app(port, web(tmp_path), **kw)
        started.append(serve(app, port))
        return port, app
    yield make
    for server, t in started:
        server.should_exit = True; t.join(5)
class Viewer:
    """A fake browser tab: WebSocket client that records the commands it receives and answers through `answer`."""
    def __init__(self, port, session, case="A", answer=None, hello_session=True):
        self.port, self.session, self.case, self.answer = port, session, case, answer
        self.hello_session, self.got, self.closed = hello_session, [], False
        self.ready, self.task = asyncio.Event(), None
    async def run(self):
        async with connect(f"ws://127.0.0.1:{self.port}/ws/viewer", additional_headers=origin(self.port)) as ws:
            hello = {"type": "hello", "viewer_id": "fake", "case_id": self.case, "state": state_for(self.case)}
            if self.hello_session: hello["session_id"] = self.session
            await ws.send(json.dumps(hello))
            self.ready.set()
            try:
                async for raw in ws:
                    msg = json.loads(raw); self.got.append(msg)
                    rep = self.answer(msg) if self.answer else self.echo(msg)
                    if rep is not None:
                        await ws.send(json.dumps(rep))
            finally:
                self.closed = True
    def echo(self, msg):
        return {"type": "reply", "id": msg["id"], "ok": True, "error": None, "state": state_for(self.case), "case_id": self.case}
    async def start(self):
        self.task = asyncio.create_task(self.run())
        await asyncio.wait_for(self.ready.wait(), 5); await asyncio.sleep(0.1)
        return self
def client(port, session=None):
    h = origin(port)
    if session: h["X-CaseLens-Session"] = session
    return httpx.AsyncClient(base_url=f"http://127.0.0.1:{port}", headers=h, timeout=15)
CMD = {"name": "reset_view", "args": {}}
SA, SB = "a" * 32, "b" * 32
def test_commands_go_only_to_their_own_session_and_second_tab_keeps_first(make_live):
    port, _ = make_live()
    async def go():
        a = await Viewer(port, SA, "A").start()
        b = await Viewer(port, SB, "B").start()
        await asyncio.sleep(0.1)
        assert not a.closed and not b.closed                       # a second tab does not close the first (R2)
        async with client(port, SA) as ca, client(port, SB) as cb:
            assert (await ca.post("/api/viewer/command", json=CMD)).json()["state"]["case"]["id"] == "A"
            assert (await cb.post("/api/viewer/command", json=CMD)).json()["state"]["case"]["id"] == "B"
            assert (await ca.get("/api/viewer/state")).json()["case"]["id"] == "A"       # no cross-tab state (R4)
            assert (await cb.get("/api/viewer/state")).json()["case"]["id"] == "B"
        assert len(a.got) == 1 and len(b.got) == 1
        m = a.got[0]
        assert m["session_id"] == SA and m["case_id"] == "A" and m["seq"] == 1 and m["ttl_ms"] == 5000 and m["age_ms"] == 0 and m["issued_at"] > 0
        a.task.cancel(); b.task.cancel()
    arun(go())
def test_header_required_with_two_sessions_and_unknown_session(make_live):
    port, _ = make_live()
    async def go():
        a = await Viewer(port, SA, "A").start()
        async with client(port) as c:
            assert (await c.post("/api/viewer/command", json=CMD)).status_code == 200      # one local session: no header needed
            b = await Viewer(port, SB, "B").start()
            assert (await c.post("/api/viewer/command", json=CMD)).status_code == 409      # two: never guess
            assert (await c.get("/api/viewer/state")).status_code == 409
            assert (await c.post("/api/viewer/command", json=CMD, headers={"X-CaseLens-Session": "c" * 32})).status_code == 409
            assert (await c.post("/api/viewer/command", json=CMD, headers={"X-CaseLens-Session": "bad id!"})).status_code == 400
            assert (await c.post("/api/viewer/command", json=CMD, headers={"X-CaseLens-Session": SB})).status_code == 200
            b.task.cancel()
        a.task.cancel()
    arun(go())
def test_non_local_env_never_uses_the_headerless_shortcut(make_live):
    port, _ = make_live(settings=load_settings({"CASELENS_ENV": "aws"}))
    async def go():
        a = await Viewer(port, SA).start()
        async with client(port) as c:
            assert (await c.post("/api/viewer/command", json=CMD)).status_code == 409
            assert (await c.post("/api/viewer/command", json=CMD, headers={"X-CaseLens-Session": SA})).status_code == 200
        a.task.cancel()
    arun(go())
def test_reconnect_of_same_session_replaces_only_its_own_socket(make_live):
    port, _ = make_live()
    async def go():
        a1 = await Viewer(port, SA, "A").start()
        b = await Viewer(port, SB, "B").start()
        a2 = await Viewer(port, SA, "A").start()
        await asyncio.sleep(0.2)
        assert a1.closed and not b.closed and not a2.closed
        async with client(port, SA) as c:
            assert (await c.post("/api/viewer/command", json=CMD)).status_code == 200
        assert len(a2.got) == 1 and not a1.got
        a2.task.cancel(); b.task.cancel()
    arun(go())
def test_replies_are_matched_once_by_id():
    async def go():
        h = hubmod.Hub("s" * 16)
        h.poll_seen = time.monotonic()
        t = asyncio.create_task(h.send_command("reset_view", {}))
        msg = await h.poll()
        rep = {"id": msg["id"], "state": state_for("A")}
        assert h.on_reply(dict(rep)) is True
        assert h.on_reply(dict(rep)) is False                         # a repeated reply for the same id does nothing
        assert (await t)["id"] == msg["id"]
    arun(go())
def test_timed_out_polling_command_is_removed_from_the_queue():
    async def go():
        h = hubmod.Hub("s" * 16)
        h.poll_seen = time.monotonic()
        with pytest.raises(hubmod.ViewerTimeout):
            await h.send_command("reset_view", {}, timeout=0.1)
        assert h.queued == 0 and h.pending == {}
        assert await h.poll(wait=0.1) is None                          # nothing late is delivered (R5)
    arun(go())
def test_poll_never_delivers_an_expired_command():
    async def go():
        h = hubmod.Hub("s" * 16)
        h.poll_seen = time.monotonic()
        t = asyncio.create_task(h.send_command("reset_view", {}, timeout=0.3))
        await asyncio.sleep(0.05)
        h._queue[0]["_t0"] -= 10                                       # as if it had waited past its ttl but not been cleaned
        assert await h.poll(wait=0.1) is None
        with pytest.raises(hubmod.ViewerTimeout):
            await t
    arun(go())
def test_case_switch_fails_waiting_commands_as_stale_command(make_live):
    port, _ = make_live()
    async def go():       # the viewer reports a state for another case over its own socket
        async with connect(f"ws://127.0.0.1:{port}/ws/viewer", additional_headers=origin(port)) as ws:
            await ws.send(json.dumps({"type": "hello", "session_id": SA, "case_id": "A", "state": state_for("A")}))
            await asyncio.sleep(0.1)
            async with client(port, SA) as c:
                t = asyncio.create_task(c.post("/api/viewer/command", json=CMD))
                msg = json.loads(await asyncio.wait_for(ws.recv(), 3))
                assert msg["case_id"] == "A"
                await ws.send(json.dumps({"type": "state", "state": state_for("B"), "case_id": "B"}))   # the tab switched case
                r = await asyncio.wait_for(t, 3)
                assert r.status_code == 200 and r.json()["ok"] is False and r.json()["error"]["code"] == "stale_command"
                t2 = asyncio.create_task(c.post("/api/viewer/command", json=CMD))
                assert json.loads(await asyncio.wait_for(ws.recv(), 3))["case_id"] == "B"       # new commands carry the new case
                t2.cancel()
    arun(go())
def test_polling_reply_must_come_from_the_command_owner(make_live):
    port, _ = make_live()
    async def go():
        async with client(port, SA) as ca, client(port, SB) as cb:
            assert (await ca.get("/api/viewer/poll")).status_code == 204
            assert (await cb.get("/api/viewer/poll")).status_code == 204
            post = asyncio.create_task(ca.post("/api/viewer/command", json=CMD))
            msg = (await ca.get("/api/viewer/poll")).json()
            assert msg["session_id"] == SA and msg["ttl_ms"] == 5000
            rep = {"type": "reply", "id": msg["id"], "ok": True, "error": None, "state": state_for("A")}
            assert (await cb.post("/api/viewer/reply", json=rep)).json() == {"accepted": False}       # R6
            assert (await ca.post("/api/viewer/reply", json={**rep, "session_id": SB})).status_code == 409
            assert (await ca.post("/api/viewer/reply", json=rep)).json() == {"accepted": True}
            assert (await post).json()["ok"] is True
    arun(go())
def test_agent_chat_uses_its_own_session_case_and_viewer(make_live):
    seen = []
    class Spy(StubRetriever):
        def level1_chunks(self, case_id):
            seen.append(case_id); return super().level1_chunks(case_id)
    bedrock = FakeBedrock([use("get_case_info", {}), use("control_viewer", {"name": "set_camera_view", "args": {"view": "front"}}, 2), say(GOOD)])
    port, _ = make_live(bedrock_client=bedrock, retriever=Spy([chunk()]))
    def answer_b(msg):
        st = state_for("ReMIND-013_intra"); st["camera"] = {"preset": "front"}
        return {"type": "reply", "id": msg["id"], "ok": True, "error": None, "state": st}
    async def go():
        a = await Viewer(port, SA, "ReMIND-013_pre").start()
        b = await Viewer(port, SB, "ReMIND-013_intra", answer=answer_b).start()
        async with client(port, SB) as c:
            r = await c.post("/api/agent/chat", json={"message": "q"}, timeout=30)
            assert r.status_code == 200, r.text
        assert seen and set(seen) == {"ReMIND-013_intra"}               # B's case, not A's (R3)
        assert len(b.got) == 1 and b.got[0]["name"] == "set_camera_view" and a.got == []
        a.task.cancel(); b.task.cancel()
    arun(go())
def test_ten_sessions_at_once_and_slow_chat_does_not_block_others(make_live):
    class Slow:
        def converse(self, **kw):
            time.sleep(1.5)
            return {"output": {"message": {"role": "assistant", "content": [{"text": "느린 답"}]}}}
    port, _ = make_live(bedrock_client=Slow(), settings=load_settings({"CASELENS_CHAT_CONCURRENCY": "2"}))
    sessions = [f"{i:02d}" * 16 for i in range(10)]
    async def go():
        viewers = [await Viewer(port, s, f"C{i}").start() for i, s in enumerate(sessions)]
        async def cmd(i, s):
            async with client(port, s) as c:
                r = await c.post("/api/viewer/command", json=CMD)
                return r.json()["state"]["case"]["id"]
        async with client(port, sessions[0]) as slow:
            chat = asyncio.create_task(slow.post("/api/agent/chat", json={"message": "q", "mode": "plain"}, timeout=30))
            await asyncio.sleep(0.2)
            t0 = time.monotonic()
            got = await asyncio.gather(*(cmd(i, s) for i, s in enumerate(sessions)))
            assert time.monotonic() - t0 < 1.0                           # the slow chat blocks nobody (R8)
            assert got == [f"C{i}" for i in range(10)]                   # answers never mix
            assert (await chat).status_code == 200
        for v in viewers: v.task.cancel()
    arun(go())
def test_same_session_chats_run_one_at_a_time_and_other_sessions_in_parallel(make_live):
    active, peak = {}, {"n": 0}
    class Tracker:
        def converse(self, **kw):
            active["n"] = active.get("n", 0) + 1; peak["n"] = max(peak["n"], active["n"])
            time.sleep(0.5); active["n"] -= 1
            return {"output": {"message": {"role": "assistant", "content": [{"text": "x"}]}}}
    port, _ = make_live(bedrock_client=Tracker(), settings=load_settings({"CASELENS_CHAT_CONCURRENCY": "4"}))
    body = {"message": "q", "mode": "plain"}
    async def go():
        async with client(port, SA) as c:
            await asyncio.gather(c.post("/api/agent/chat", json=body, timeout=30), c.post("/api/agent/chat", json=body, timeout=30))
        assert peak["n"] == 1                                            # one tab: serialized
        async with client(port, SA) as ca, client(port, SB) as cb:
            await asyncio.gather(ca.post("/api/agent/chat", json=body, timeout=30), cb.post("/api/agent/chat", json=body, timeout=30))
        assert peak["n"] == 2                                            # two tabs: parallel
    arun(go())
def test_global_semaphore_limits_concurrent_chats(make_live):
    active, peak = {"n": 0}, {"n": 0}
    class Tracker:
        def converse(self, **kw):
            active["n"] += 1; peak["n"] = max(peak["n"], active["n"]); time.sleep(0.4); active["n"] -= 1
            return {"output": {"message": {"role": "assistant", "content": [{"text": "x"}]}}}
    port, _ = make_live(bedrock_client=Tracker(), settings=load_settings({"CASELENS_CHAT_CONCURRENCY": "2"}))
    async def go():
        async def one(s):
            async with client(port, s) as c:
                return (await c.post("/api/agent/chat", json={"message": "q", "mode": "plain"}, timeout=30)).status_code
        assert await asyncio.gather(*(one(f"{i:02d}" * 16) for i in range(5))) == [200] * 5
    arun(go())
    assert peak["n"] == 2
def test_host_and_origin_allow_list_for_http_and_websocket(make_live):
    port, _ = make_live(settings=load_settings({"CASELENS_ENV": "aws"}))
    async def go():
        async with httpx.AsyncClient(base_url=f"http://127.0.0.1:{port}", timeout=5) as c:
            assert (await c.get("/api/health", headers={"Host": "app.example.test"})).status_code == 200
            assert (await c.get("/api/health", headers={"Host": "app.example.test:80", "Origin": "http://app.example.test"})).status_code == 200
            assert (await c.get("/api/health", headers={"Host": "evil.example"})).status_code == 403
            assert (await c.get("/api/health", headers={"Host": "app.example.test", "Origin": "http://evil.example"})).status_code == 403
        async def ws_ok(host, org):
            async with connect(f"ws://127.0.0.1:{port}/ws/viewer", additional_headers={"Host": host, "Origin": org}) as ws:
                await ws.send(json.dumps({"type": "hello", "session_id": SA, "state": {}}))
                await asyncio.sleep(0.2)
                return True
        assert await ws_ok("app.example.test", "http://app.example.test")
        for host, org in [("evil.example", "http://app.example.test"), ("app.example.test", "http://evil.example")]:
            with pytest.raises(Exception):
                async with connect(f"ws://127.0.0.1:{port}/ws/viewer", additional_headers={"Host": host, "Origin": org}) as ws:
                    await ws.send(json.dumps({"type": "hello", "state": {}})); await asyncio.wait_for(ws.recv(), 2)
    arun(go())
def test_idle_sessions_expire_and_connected_ones_stay():
    async def go():
        reg = hubmod.HubRegistry(ttl=0.05)
        h = reg.get_or_create("x" * 16)
        await asyncio.sleep(0.1)
        reg.sweep()
        assert "x" * 16 not in reg.hubs
        h2 = reg.get_or_create("y" * 16); h2.poll_seen = time.monotonic() + 100        # polling viewer counts as connected
        await asyncio.sleep(0.1)
        reg.sweep()
        assert "y" * 16 in reg.hubs
    arun(go())
# ---- daily chat cap
HOST = "http://127.0.0.1:8000"
def capped(limit="2"):
    app = create_app(port=8000, bedrock_client=FakeBedrock([say("답")]), settings=load_settings({"CASELENS_DAILY_CHAT_LIMIT": limit}))
    return app, TestClient(app, base_url=HOST)
def test_daily_cap_blocks_after_limit_with_korean_message_and_viewer_keeps_working():
    app, c = capped("2")
    body = {"message": "q", "mode": "plain"}
    assert c.post("/api/agent/chat", json=body).status_code == 200
    assert c.post("/api/agent/chat", json=body).status_code == 200
    r = c.post("/api/agent/chat", json=body)
    assert r.status_code == 429 and "한도" in r.json()["detail"] and "하루 전체 2회" in r.json()["detail"]
    assert int(r.headers["retry-after"]) > 0
    assert c.post("/api/agent/chat", json=body, headers={"X-CaseLens-Session": SB, "X-Forwarded-For": "other.example.test"}).status_code == 429   # global, not per user/IP
    for path in ["/api/health", "/api/cases", "/index.html", "/api/suggestions/ReMIND-013_pre"]:
        assert c.get(path).status_code == 200, path                     # the viewer and its data keep working
    assert c.post("/api/viewer/command", json=CMD).status_code == 409   # (no viewer here; not 429)
def test_daily_cap_counts_agent_mode_and_not_rejected_requests():
    app = create_app(port=8000, bedrock_client=FakeBedrock([say(GOOD)]), retriever=StubRetriever([chunk()]),
                     settings=load_settings({"CASELENS_DAILY_CHAT_LIMIT": "1"}))
    c = TestClient(app, base_url=HOST)
    assert c.post("/api/agent/chat", json={"message": "x"}).status_code == 409                  # no case: not counted
    assert c.post("/api/agent/chat", json={"message": "x", "case_id": "ReMIND-013_pre; rm"}).status_code == 422   # invalid: not counted
    assert c.post("/api/agent/chat", json={"message": "q", "case_id": "ReMIND-013_pre"}).status_code == 200
    assert c.post("/api/agent/chat", json={"message": "q", "case_id": "ReMIND-013_pre"}).status_code == 429
def test_daily_cap_resets_on_the_next_day_and_default_is_500():
    clock = {"t": datetime.datetime(2026, 12, 1, 23, 59, 0, tzinfo=KST)}
    cap = DailyCap(2, now=lambda: clock["t"])
    assert cap.try_take() and cap.try_take() and not cap.try_take()
    assert cap.seconds_to_reset() == 60
    clock["t"] = datetime.datetime(2026, 12, 2, 0, 0, 1, tzinfo=KST)
    assert cap.try_take() and cap.count == 1
    assert load_settings({}).daily_chat_limit == 500
    assert load_settings({"CASELENS_DAILY_CHAT_LIMIT": "7"}).daily_chat_limit == 7
    assert "자정" in cap.message() and "3D 뷰어" in cap.message()
