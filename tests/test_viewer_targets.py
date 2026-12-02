"""Stage 4: the AI targets the left or right panel. Envelope field `viewer`, no_such_viewer / ambiguous_viewer,
per-panel stale handling, verify on the target panel's schema-1 state, old clients (no viewer) = active panel."""
import asyncio, json
import pytest
from pydantic import ValidationError
from caselens_server import hub as hubmod
from caselens_server.models import ChatRequest, command_adapter, to_wire
from caselens_agent.tools import execute_tool, ToolError
from caselens_agent.prompts import system_prompt
from test_agent import FakeViewer, ctx, run
from test_backend_models import STATE, arun, origin
from test_hub_sessions import Viewer, client, make_live, state_for  # noqa: F401

A, B = "ReMIND-013_pre", "ReMIND-066_intra"


def panel(case, **kw):
    st = json.loads(json.dumps(STATE)); st["case"] = {"id": case}; st.update(kw)
    return st


def full(left, right=None, active="left"):
    """A schema-2 state as the browser sends it: the active panel's fields flattened at the top."""
    cur = left if active == "left" else right
    return {**cur, "schema": 2, "layout": {"mode": "split" if right else "single", "ratio": 0.5, "maximized": None},
            "active": active, "viewers": {"left": left, "right": right}}


class WS:
    def __init__(self): self.sent = []
    async def send_json(self, m): self.sent.append(m)
    async def close(self, code=1000): pass


async def attached(state, case_id=None):
    h = hubmod.Hub("s" * 16); ws = WS()
    await h.attach(ws, "v", state, case_id)
    return h, ws


# ---- models
def test_to_wire_carries_the_viewer_envelope():
    c = command_adapter.validate_python({"name": "set_modality", "args": {"modality": "flair"}})
    assert to_wire(c) == {"name": "set_modality", "args": {"modality": "flair"}, "viewer": "active"}      # default: the active panel
    c = command_adapter.validate_python({"name": "reset_view", "viewer": "right"})
    assert to_wire(c) == {"name": "reset_view", "args": {}, "viewer": "right"}
    with pytest.raises(ValidationError):
        command_adapter.validate_python({"name": "reset_view", "viewer": "middle"})
    with pytest.raises(ValidationError):                  # the viewer is an envelope field, never an argument
        command_adapter.validate_python({"name": "set_modality", "args": {"modality": "t1", "viewer": "right"}})


def test_chat_request_takes_panels_and_active():
    r = ChatRequest(message="x", case_id=A, viewers=[{"id": "left", "case_id": A}, {"id": "right", "case_id": B}], active="right")
    assert r.active == "right" and len(r.viewers) == 2
    with pytest.raises(ValidationError):
        ChatRequest(message="x", active="both")


# ---- hub
def test_old_client_without_viewers_is_one_active_left_panel():
    async def go():
        h, ws = await attached(panel(A))
        assert h.cases == {"left": A} and h.active == "left" and h.case_id == A
        t = asyncio.create_task(h.send_command("reset_view", {}))            # no viewer given: the active panel
        await asyncio.sleep(0.05)
        m = ws.sent[0]
        assert m["viewer"] == "left" and m["case_id"] == A
        h.on_reply({"id": m["id"], "state": panel(A)})                      # a flat reply without `viewer`, as an old bridge sends
        assert (await t)["viewer"] == "left"
        with pytest.raises(hubmod.NoSuchViewer):
            await h.send_command("reset_view", {}, viewer="right")
    arun(go())


def test_no_such_viewer_in_single_layout_and_after_close():
    async def go():
        h, _ = await attached(full(panel(A)))
        with pytest.raises(hubmod.NoSuchViewer):
            await h.send_command("reset_view", {}, viewer="right")
        h.on_state(full(panel(A), panel(B)))
        assert h.resolve("right") == "right"
        h.on_state(full(panel(A)))                                          # the right panel was closed
        with pytest.raises(hubmod.NoSuchViewer):
            h.resolve("right")
    arun(go())


def test_active_follows_the_user_and_case_selector_resolves_the_panel():
    async def go():
        h, _ = await attached(full(panel(A), panel(B), active="right"))
        assert h.resolve("active") == "right" and h.case_id == B            # the user's active panel is the default target
        assert h.resolve("active", A) == "left" and h.resolve("active", B) == "right"
        assert h.resolve("left") == "left"
        with pytest.raises(hubmod.NoSuchViewer):
            h.resolve("active", "ReMIND-110_pre")                           # a case that is not open
        with pytest.raises(hubmod.StaleCommand):
            h.resolve("left", B)                                            # explicit panel + a case it does not show
        h.on_state(full(panel(A), panel(A), active="left"))
        with pytest.raises(hubmod.AmbiguousViewer):
            h.resolve("active", A)                                          # both panels show it: left or right must be named
        assert h.resolve("right", A) == "right"
    arun(go())


def test_command_envelope_goes_to_the_target_panel_with_its_case():
    async def go():
        h, ws = await attached(full(panel(A), panel(B), active="left"))
        t = asyncio.create_task(h.send_command("set_modality", {"modality": "flair"}, viewer="right"))
        await asyncio.sleep(0.05)
        m = ws.sent[0]
        assert m["viewer"] == "right" and m["case_id"] == B                 # case_id is the target panel's case, not the active one's
        h.on_reply({"id": m["id"], "viewer": "right", "state": panel(B, modality="flair")})
        rep = await t
        assert rep["viewer"] == "right"
        # the reply updated only the right panel in the cached schema-2 state; the active panel stays left
        assert h.last_state["viewers"]["right"]["modality"] == "flair" and h.last_state["viewers"]["left"]["modality"] == "t1ce"
        assert h.active == "left" and h.last_state["active"] == "left" and h.last_state["modality"] == "t1ce"
    arun(go())


def test_stale_is_per_panel_a_left_case_change_keeps_the_right_command():
    async def go():
        h, ws = await attached(full(panel(A), panel(B)))
        right = asyncio.create_task(h.send_command("reset_view", {}, viewer="right"))
        left = asyncio.create_task(h.send_command("reset_view", {}, viewer="left"))
        await asyncio.sleep(0.05)
        h.on_state(full(panel("ReMIND-110_pre"), panel(B)))                  # the left panel switched case
        with pytest.raises(hubmod.StaleCommand):
            await left
        assert not right.done()                                             # the right command is still waiting
        rid = ws.sent[0]["id"]
        h.on_reply({"id": rid, "viewer": "right", "state": panel(B)})
        assert (await right)["viewer"] == "right"
        # the other way round: a right case change kills a right command only
        l2 = asyncio.create_task(h.send_command("reset_view", {}, viewer="left"))
        r2 = asyncio.create_task(h.send_command("reset_view", {}, viewer="right"))
        await asyncio.sleep(0.05)
        h.on_state(full(panel("ReMIND-110_pre"), panel(A)))
        with pytest.raises(hubmod.StaleCommand):
            await r2
        assert not l2.done()
        h.on_reply({"id": ws.sent[-2]["id"], "viewer": "left", "state": panel("ReMIND-110_pre")})
        await l2
    arun(go())


# ---- REST through a live server: verify reads the target panel's state
def test_verify_gets_the_target_panels_schema1_state_and_no_such_viewer(make_live):
    port, _ = make_live()
    S = "e" * 32

    def answer(msg):
        side = msg["viewer"]
        case = B if side == "right" else A
        return {"type": "reply", "id": msg["id"], "ok": True, "error": None, "viewer": side, "case_id": case,
                "state": panel(case, modality="flair")}

    class V2(Viewer):
        async def run(self):                                                # hello with a schema-2 state
            from websockets.asyncio.client import connect
            async with connect(f"ws://127.0.0.1:{self.port}/ws/viewer", additional_headers=origin(self.port)) as ws:
                await ws.send(json.dumps({"type": "hello", "viewer_id": "fake", "session_id": self.session, "case_id": A, "state": full(panel(A), panel(B))}))
                self.ready.set()
                async for raw in ws:
                    msg = json.loads(raw); self.got.append(msg)
                    await ws.send(json.dumps(answer(msg)))

    async def go():
        v = await V2(port, S).start()
        async with client(port, S) as c:
            r = (await c.post("/api/viewer/command", json={"name": "set_modality", "args": {"modality": "flair"}, "viewer": "right"})).json()
            assert r["ok"] and r["verified"] is True and r["viewer"] == "right" and r["state"]["case"]["id"] == B and r["state"]["schema"] == 1
            assert v.got[-1]["viewer"] == "right" and v.got[-1]["case_id"] == B
            r = (await c.post("/api/viewer/command", json={"name": "set_modality", "args": {"modality": "t2"}})).json()      # default = active (left)
            assert r["viewer"] == "left" and r["verified"] is False and r["mismatches"]                                    # panel says flair, t2 asked
            st = (await c.get("/api/viewer/state")).json()
            assert st["schema"] == 2 and st["viewers"]["right"]["case"]["id"] == B
            bad = (await c.post("/api/viewer/command", json={"name": "reset_view", "viewer": "middle"}))
            assert bad.status_code == 422
        v.task.cancel()
    arun(go())


def test_rest_no_such_viewer_result_is_an_error_not_a_crash(make_live):
    port, _ = make_live()
    S = "d" * 32

    async def go():
        v = await Viewer(port, S, "A").start()                               # old client: flat state, one panel
        async with client(port, S) as c:
            r = (await c.post("/api/viewer/command", json={"name": "reset_view", "viewer": "right"})).json()
            assert r["ok"] is False and r["error"]["code"] == "no_such_viewer" and r["verified"] is False
            r = (await c.post("/api/viewer/command", json={"name": "reset_view"})).json()
            assert r["ok"] is True                                           # no viewer field: the active panel, as before
        assert len(v.got) == 1 and v.got[0]["viewer"] == "left"
        v.task.cancel()
    arun(go())


# ---- tools
def test_control_viewer_passes_viewer_and_records_panel_and_case():
    v = FakeViewer()
    res = run(execute_tool("control_viewer", {"name": "set_modality", "args": {"modality": "flair"}, "viewer": "right"}, c := ctx(viewer=v)))
    assert v.targets == [("right", None)] and res["verified"] is True
    assert c.viewer_commands == [{"name": "set_modality", "args": {"modality": "flair"}, "viewer": "right", "case_id": "ReMIND-013_pre"}]
    run(execute_tool("control_viewer", {"name": "reset_view"}, c))
    assert v.targets[-1] == ("active", None) and c.viewer_commands[-1]["viewer"] == "left"      # the record names the panel that ran it
    run(execute_tool("control_viewer", {"name": "reset_view", "case_id": "ReMIND-013_pre"}, c))
    assert v.targets[-1] == ("active", "ReMIND-013_pre")
    for bad in ({"viewer": "both"}, {"viewer": 1}, {"case_id": "a b"}, {"panel": "left"}):
        with pytest.raises(ToolError):
            run(execute_tool("control_viewer", {"name": "reset_view", **bad}, c))


def test_get_viewer_state_targets_a_panel():
    v = FakeViewer()
    c = ctx(viewer=v)
    run(execute_tool("get_viewer_state", {"viewer": "left"}, c))
    run(execute_tool("get_viewer_state", {}, c))
    assert v.state_calls == [("left", None), ("active", None)]

    class Missing(FakeViewer):
        async def state(self, viewer="active", case_id=None):
            raise hubmod.NoSuchViewer("there is no right panel")
    with pytest.raises(ToolError, match="no_such_viewer"):
        run(execute_tool("get_viewer_state", {"viewer": "right"}, ctx(viewer=Missing())))


def test_agent_cannot_open_cases():
    from caselens_agent.tools import TOOL_SPECS
    names = {t["toolSpec"]["name"] for t in TOOL_SPECS}
    assert "load_case" not in names
    with pytest.raises(ToolError):
        run(execute_tool("control_viewer", {"name": "load_case", "args": {"case_id": B}}, ctx()))


def test_prompt_names_the_panels_and_the_targeting_rule():
    p = system_prompt(A, "ReMIND-013", {"left": A, "right": B}, "right")
    assert "viewer" in p and "no_such_viewer" in p and "ambiguous_viewer" in p
    assert f"왼쪽(left) = {A}" in p and f"오른쪽(right) = {B}" in p and "오른쪽(right)입니다" in p
    assert "지금 화면은 둘로" not in system_prompt(A, "ReMIND-013", {"left": A}, "left")      # single panel: no panel line
