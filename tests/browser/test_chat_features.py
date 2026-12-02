"""Chat panel features in a real browser against the real backend, with the agent answer stubbed (no Bedrock):
suggestion buttons, source click -> document drawer, replay of recorded viewer commands and the case-mismatch notice."""
import json
from .conftest import wait_case
from .test_backend_e2e import backend, open_viewer, page_state  # noqa: F401
def stub_chat(page, tumor, requests):
    cmds = [{"name": "set_camera_view", "args": {"view": "top"}}, {"name": "set_brain_opacity", "args": {"value": 0.4}},
            {"name": "highlight_segmentation", "args": {"structure": tumor}}]
    answer = {"mode": "agent", "answer": "종양을 위쪽에서 보여 드렸어요. [eano-2021#05 | L3]", "sections": None, "validation": {"checked": False, "ok": True},
              "citations": [{"id": "eano-2021#05", "level": 3, "title": "EANO guidelines", "source_url": "https://pmc.ncbi.nlm.nih.gov/articles/PMC7904519/", "retrieved": True},
                            {"id": "who-cns5-summary", "level": 3, "title": "WHO CNS5 summary", "source_url": "https://pmc.ncbi.nlm.nih.gov/articles/PMC8328013/", "retrieved": True}],
              "viewer_commands": cmds, "tool_log": []}
    def handle(route):
        requests.append(json.loads(route.request.post_data))
        route.fulfill(status=200, content_type="application/json", body=json.dumps(answer))
    page.route("**/api/agent/chat", handle)
def test_suggestions_source_drawer_and_replay(page, backend):  # noqa: F811
    open_viewer(page, backend)
    page.wait_for_function("() => !document.getElementById('clChatInput').disabled", timeout=15000)
    s0 = page_state(page)
    tumor = [k for k, v in s0["structures"].items() if v["volume_ml"]][-1]
    reqs = []
    stub_chat(page, tumor, reqs)
    # 1) three suggestions in the empty chat; the control one is marked
    page.wait_for_selector("#clChatLog .sugs .sug", timeout=10000)
    assert page.locator("#clChatLog .sug").count() == 3
    assert page.locator("#clChatLog .sug.ctl .tag").inner_text() == "화면 조작" and page.locator("#clChatLog .sug.ctl svg").count() == 1
    assert page.locator("#clChatLog .sug .sq").all_inner_texts() == ["이 증례에서 확인된 진단 정보는?", "IDH 변이는 무엇을 뜻하나요?", "종양을 위쪽에서 보여 줘"]
    page.locator("#clChatLog .sug.ctl").click()                     # clicking sends at once
    page.wait_for_selector("#clChatLog .replay", timeout=10000)
    assert reqs[0]["message"] == "종양을 위쪽에서 보여 줘"
    assert page.locator("#clChatLog .sugs").count() == 0            # big buttons are gone, small chips sit above the input
    assert page.locator("#clSugChips .chip").count() == 3 and page.locator("#clSugChips").is_visible()
    # 2) source click opens the document drawer (text only, chunk highlighted); quote_only shows no text
    page.locator(".evid .src").first.click()
    page.wait_for_selector("#clDocBody mark", timeout=10000)
    assert page.locator("#clDoc").is_visible() and "EANO" in page.inner_text("#clDocTitle")
    assert page.locator("#clDocBody mark").inner_text().strip()
    assert page.locator("#clDocBody a.dlink").get_attribute("target") == "_blank"
    page.click("#clDocClose")
    page.locator(".evid .src").nth(1).click()
    page.wait_for_selector("#clDocBody .dnote", timeout=10000)
    assert page.locator("#clDocBody mark").count() == 0 and page.locator("#clDocBody pre").count() == 0
    page.keyboard.press("Escape")
    assert not page.locator("#clDoc").is_visible()
    # 2b) an inline .cite marker opens the drawer as well
    page.keyboard.press("Escape")
    assert not page.locator("#clDoc").is_visible()
    page.locator("#clChatLog .bubble button.cite").first.click()
    page.wait_for_selector("#clDocBody mark", timeout=10000)
    assert page.locator("#clDoc").is_visible()
    page.keyboard.press("Escape")
    # 3) replay: viewer state after replay matches the recorded commands
    page.evaluate("() => window.CaseLens.execute({ id: 'r', name: 'reset_view' })")
    page.locator("#clChatLog .rbtn", has_text="설명 다시 보기").click()
    page.wait_for_function("() => /^1\\/3 /.test(document.querySelector('#clChatLog .rstep').textContent)", timeout=5000)
    assert page.locator("#clChatLog .rbtn.stop").is_visible()
    page.wait_for_function("() => /재생이 끝났어요/.test(document.querySelector('#clChatLog .rstep').textContent)", timeout=15000)
    st = page_state(page)
    assert st["camera"]["preset"] == "top" and st["brain"]["opacity"] == 0.4 and st["highlight"] == tumor
    # stop button ends playback early
    page.evaluate("() => window.CaseLens.execute({ id: 'r', name: 'reset_view' })")
    page.locator("#clChatLog .rbtn", has_text="설명 다시 보기").click()
    page.locator("#clChatLog .rbtn.stop").click()
    page.wait_for_function("() => /중지했어요/.test(document.querySelector('#clChatLog .rstep').textContent)", timeout=5000)
    assert page_state(page)["highlight"] is None
    # 4) another case is open: no replay, a notice names the original case, the button switches back
    r = page.evaluate("() => window.CaseLens.execute({ id: 'c', name: 'load_case', args: { case_id: 'ReMIND-013_intra' } })")
    assert r["ok"]
    wait_case(page, "ReMIND-013_intra")
    before = page_state(page)
    page.locator("#clChatLog .rbtn", has_text="설명 다시 보기").click()
    note = page.locator("#clChatLog .rnote")
    assert note.is_visible() and "ReMIND-013_pre" in note.inner_text()
    assert page_state(page)["camera"] == before["camera"] and page_state(page)["highlight"] == before["highlight"]
    note.locator(".rbtn").click()
    wait_case(page, "ReMIND-013_pre")
    assert not page.locator("#clChatLog .rnote").is_visible()
    # suggestions follow the case
    page.wait_for_function("() => document.querySelector('#clSugChips') && !document.querySelector('#clSugChips').textContent.includes('남은 종양')", timeout=5000)
    assert page.errors == []
def test_suggestions_change_with_case(page, backend):  # noqa: F811
    open_viewer(page, backend, "ReMIND-013_intra")
    page.wait_for_selector("#clChatLog .sugs .sug", timeout=15000)
    assert "남은 종양을 보여 줘" in page.locator("#clChatLog .sug .sq").all_inner_texts()
    assert page.errors == []
