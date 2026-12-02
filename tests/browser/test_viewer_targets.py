"""Stage 4 in a real browser against the real backend: REST commands with `viewer` change only that panel, the schema-2 state reaches the
server, the chat shows and sends the AI target, and replay applies recorded commands to the panel showing their case (no Bedrock)."""
import json, time
import httpx
from .test_backend_e2e import backend, open_viewer, page_state  # noqa: F401
from .test_split_view import A, B, split
def wait_server(base, check, what):
    for _ in range(100):
        r = httpx.get(base + "/api/viewer/state", timeout=10)
        if r.status_code == 200 and check(r.json()): return r.json()
        time.sleep(0.1)
    raise AssertionError("server never saw " + what)
def cmd(base, name, args=None, **kw):
    return httpx.post(base + "/api/viewer/command", json={"name": name, "args": args or {}, **kw}, timeout=20, headers={"Origin": base}).json()
def panel(pg, side):
    return pg.evaluate("(s) => window.CaseLens.getState().viewers[s]", side)
def test_rest_command_changes_only_the_right_panel(page, backend):  # noqa: F811
    open_viewer(page, backend); split(page)
    st = wait_server(backend, lambda s: (s.get("viewers") or {}).get("right"), "the right panel")
    assert st["schema"] == 2 and st["viewers"]["left"]["case"]["id"] == A and st["viewers"]["right"]["case"]["id"] == B and st["active"] == "left"
    l0, r0 = panel(page, "left"), panel(page, "right")
    want = next(m["canonical"] for m in r0["available_modalities"] if m["canonical"] != r0["modality"])
    r = cmd(backend, "set_modality", {"modality": want}, viewer="right")
    assert r["ok"] is True and r["verified"] is True and r["viewer"] == "right" and r["state"]["case"]["id"] == B     # verify read the right panel
    assert panel(page, "left") == l0 and panel(page, "right")["modality"] == want and page.evaluate("window.CaseViewers.active") == "left"
    # no viewer = the active panel (left); the user then activates the right panel and the default follows
    wl = next(m["canonical"] for m in l0["available_modalities"] if m["canonical"] != l0["modality"])
    r = cmd(backend, "set_modality", {"modality": wl})
    assert r["viewer"] == "left" and r["verified"] is True and panel(page, "right")["modality"] == want
    page.click("#paneR .phead")
    page.wait_for_function("() => window.CaseViewers.active === 'right'")
    wait_server(backend, lambda s: s.get("active") == "right", "the active panel change")
    assert cmd(backend, "reset_view")["viewer"] == "right"
    # a case id picks the panel; an unknown case or a closed panel is an error result, not a crash
    r = cmd(backend, "reset_view", viewer="left")
    assert r["ok"] is True and r["viewer"] == "left"
    page.evaluate("() => window.CaseWorkspace.unsplit()")
    wait_server(backend, lambda s: not (s.get("viewers") or {}).get("right"), "the closed right panel")
    r = cmd(backend, "reset_view", viewer="right")
    assert r["ok"] is False and r["error"]["code"] == "no_such_viewer"
    assert cmd(backend, "reset_view")["ok"] is True
    assert page.errors == []
def stub_chat(page, cmds, requests):
    answer = {"mode": "agent", "answer": "화면을 바꿨어요. [eano-2021#05 | L3]", "sections": None, "validation": {"checked": False, "ok": True},
              "citations": [{"id": "eano-2021#05", "level": 3, "title": "EANO guidelines", "source_url": "https://pmc.ncbi.nlm.nih.gov/articles/PMC7904519/", "retrieved": True}],
              "viewer_commands": cmds, "tool_log": []}
    def handle(route):
        requests.append(json.loads(route.request.post_data))
        route.fulfill(status=200, content_type="application/json", body=json.dumps(answer))
    page.route("**/api/agent/chat", handle)
def ask(page, text):
    page.fill("#clChatInput", text); page.press("#clChatInput", "Enter")
    page.wait_for_selector("#clChatLog .replay", timeout=10000)
def test_target_line_chat_body_and_replay(page, backend):  # noqa: F811
    open_viewer(page, backend); split(page)
    page.wait_for_function("() => !document.getElementById('clChatInput').disabled", timeout=15000)
    # the line above the input names the active panel and its case, and follows the user's click
    assert page.inner_text("#clTarget") == f"AI 대상: 왼쪽 · {A}"
    page.click("#paneR .phead")
    page.wait_for_function("(t) => document.getElementById('clTarget').textContent === t", arg=f"AI 대상: 오른쪽 · {B}")
    page.click("#paneL .phead")
    page.wait_for_function("(t) => document.getElementById('clTarget').textContent === t", arg=f"AI 대상: 왼쪽 · {A}")
    assert page.locator("#paneL .pbadge").is_visible() and not page.locator("#paneR .pbadge").is_visible()
    # recorded commands: the first says viewer left but its case is shown on the right -> the case wins
    cmds = [{"name": "set_camera_view", "args": {"view": "top"}, "viewer": "left", "case_id": B},
            {"name": "set_camera_view", "args": {"view": "bottom"}, "viewer": "left", "case_id": A}]
    reqs = []; stub_chat(page, cmds, reqs)
    ask(page, "오른쪽 화면을 위에서 보여 줘")
    assert reqs[0]["case_id"] == A and reqs[0]["active"] == "left"
    assert reqs[0]["viewers"] == [{"id": "left", "case_id": A}, {"id": "right", "case_id": B}]
    l0 = panel(page, "left")["camera"]
    page.locator("#clChatLog .rbtn", has_text="설명 다시 보기").click()
    page.wait_for_function("() => /재생이 끝났어요/.test(document.querySelector('#clChatLog .rstep').textContent)", timeout=15000)
    assert panel(page, "right")["camera"]["preset"] == "top" and panel(page, "left")["camera"]["preset"] == "bottom"
    assert page.evaluate("window.CaseViewers.active") == "left"          # replay does not change the active panel
    # a recorded case that is open in no panel: nothing runs, a notice offers to open it
    page.evaluate("() => window.CaseLens.execute({ id: 'x', name: 'reset_view', viewer: 'right' })")
    reqs2 = []; page.unroute("**/api/agent/chat")
    stub_chat(page, [{"name": "set_camera_view", "args": {"view": "front"}, "viewer": "right", "case_id": "ReMIND-110_pre"}], reqs2)
    page.click("#clReset")
    ask(page, "다시")
    page.locator("#clChatLog .rbtn", has_text="설명 다시 보기").click()
    note = page.locator("#clChatLog .rnote")
    assert note.is_visible() and "ReMIND-110_pre" in note.inner_text()
    assert panel(page, "right")["camera"]["preset"] == "home"
    assert page.errors == []
