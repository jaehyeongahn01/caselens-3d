"""Answer layout in the real panel with a stubbed answer (no Bedrock): one continuous flow, A-/A+ scaling,
evidence legend, and the feedback buttons staying above the footer note even for a short answer."""
import json
from .test_backend_e2e import backend, open_viewer  # noqa: F401
ANSWER = {"mode": "agent", "answer": "x", "validation": {"checked": True, "ok": True, "errors": []}, "viewer_commands": [], "tool_log": [],
          "sections": {"general": "IDH 변이는 효소 유전자의 변이입니다. [eano-2021#05 | L3]", "case_facts": "이 증례는 IDH 변이가 있습니다. [L1-ReMIND-013#02 | L1]\n원하시면 화면에서 보여 드릴까요? [VIEWER-STATE | L1]", "not_available": ""},
          "citations": [{"id": "eano-2021#05", "level": 3, "title": "EANO guidelines", "retrieved": True},
                        {"id": "L1-ReMIND-013#02", "level": 1, "title": "사례 사실표", "retrieved": True}]}
def test_flow_layout_scaling_legend_and_no_overlap(page, backend):  # noqa: F811
    open_viewer(page, backend)
    page.wait_for_function("() => !document.getElementById('clChatInput').disabled", timeout=15000)
    page.route("**/api/agent/chat", lambda r: r.fulfill(status=200, content_type="application/json", body=json.dumps(ANSWER)))
    page.fill("#clChatInput", "IDH 변이는 무엇을 뜻하나요?"); page.press("#clChatInput", "Enter")
    page.wait_for_selector("#clChatLog .fb", timeout=10000)
    assert page.locator("#clChatLog details, #clChatLog summary").count() == 0 and page.locator("#clChatLog .flow .caselabel").inner_text() == "이 증례에서는"
    assert page.locator("#clChatLog .flow p.offer button").count() == 0
    assert page.locator("#clChatLog .evid .legend").count() == 1 and page.locator(".bubble button.cite.case").count() == 1 and page.locator(".bubble button.cite.lit").count() == 1
    fb, note = page.locator("#clChatLog .fb").bounding_box(), page.locator("#clNote").bounding_box()
    assert fb["y"] + fb["height"] <= note["y"] + 0.5                      # buttons end above the footer note
    assert page.locator("#clChatLog .fb button").first.bounding_box()["height"] >= 30   # not squashed
    base = page.evaluate("() => parseFloat(getComputedStyle(document.querySelector('#clChatLog .flow p, #clChatLog .flow .part')).fontSize)")
    page.click("#clFontUp"); page.click("#clFontUp")
    big = page.evaluate("() => parseFloat(getComputedStyle(document.querySelector('#clChatLog .flow p, #clChatLog .flow .part')).fontSize)")
    assert big > base * 1.2                                               # answer text follows A+
