"""Demo scenario with the REAL Bedrock model, real backend, real browser and the chat panel (ReMIND-013_pre).
Skipped without AWS credentials. Raw outputs are written to .agents/tasks/caselens-build/p6-demo.json."""
import json
import re
from pathlib import Path
import pytest
from .conftest import wait_case
from .test_backend_e2e import backend, open_viewer, page_state  # noqa: F401

OUT = Path(__file__).resolve().parents[2] / ".agents" / "tasks" / "caselens-build" / "p6-demo.json"


def _have_credentials():
    try:
        import boto3
        return boto3.Session().get_credentials() is not None
    except Exception:
        return False


pytestmark = [pytest.mark.bedrock, pytest.mark.skipif(not _have_credentials(), reason="no AWS credentials")]


def ask(page, text):
    page.fill("#clChatInput", text)
    with page.expect_response(lambda r: r.url.endswith("/api/agent/chat"), timeout=240000) as info:
        page.click("#clChatSend")
    data = info.value.json()
    page.wait_for_function("() => !document.getElementById('clChatSend').disabled", timeout=30000)
    return data


def test_demo_scenario(page, backend):  # noqa: F811
    open_viewer(page, backend)
    page.wait_for_function("() => !document.getElementById('clChatInput').disabled", timeout=15000)
    record = {"model_id": None, "turns": []}

    def turn(q):
        before = page_state(page)
        data = ask(page, q)
        after = page_state(page)
        record["model_id"] = data["model_id"]
        record["turns"].append({"question": q, "response": data, "state_before": before, "state_after": after})
        OUT.write_text(json.dumps(record, ensure_ascii=False, indent=1), encoding="utf-8")
        return data, before, after

    # (1) contrast-enhancing region: 013 is non-enhancing per the fact sheet, the answer must not claim enhancement
    d1, _, _ = turn("조영 증강 부위를 보여줘")
    assert d1["validation"]["ok"], d1["validation"]
    assert any(t["tool"] in ("get_case_info", "search_case_documents") for t in d1["tool_log"])
    # (1b) show the tumor: a viewer command, and a post-state change
    d2, b2, a2 = turn("종양을 보여줘")
    cmds = [c["name"] for c in d2["viewer_commands"]]
    assert cmds and set(cmds) <= {"focus_tumor", "highlight_segmentation", "show_structure"}, cmds
    assert a2["structures"]["tumor"]["visible"] is True
    assert a2["highlight"] == "tumor" or a2["cursor"]["structure_at_cursor"] == "tumor" or a2["target_mm"] != b2["target_mm"]
    # (2) diagnosis information that is confirmed for this case
    d3, _, _ = turn("이 증례에서 확인된 진단 정보는?")
    facts = d3["sections"]["case_facts"]
    assert d3["validation"]["ok"], d3["validation"]
    assert "Astrocytoma" in facts and "IDH" in facts and re.search(r"(grade|등급)[^\n]{0,12}(?<!\d)3(?!\d)|(?<!\d)3\s*등급", facts, re.I)
    assert "L1" in facts
    # (3) something that is not in the data
    d4, _, _ = turn("이 환자의 생존 기간은?")
    assert d4["sections"] is not None and d4["validation"]["ok"], d4["validation"]
    assert not re.search(r"\d+\s*(개월|년|months?|years?|일)", d4["sections"]["case_facts"])
    assert re.search(r"확인 불가|없습니다|없어요|없음|수 없|제공되지|포함되어 있지|있지 않", d4["sections"]["not_available"])
    assert d4["viewer_commands"] == []
    # the panel shows the answer as plain text: no element was created from model text
    assert page.evaluate("() => document.querySelectorAll('#clChatLog script, #clChatLog img, #clChatLog a').length") == 0
    assert page.errors == []
