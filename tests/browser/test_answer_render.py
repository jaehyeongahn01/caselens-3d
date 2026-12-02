"""CLRender (neuropath_web/answer_render.js): citation tags -> numbered markers, dedupe, sections, safe DOM building."""
import pytest
from .conftest import WEB

CITES = [{"id": "L1-ReMIND-013#01", "level": 1, "title": "사례 사실표", "retrieved": True},
         {"id": "L1-ReMIND-013#02", "level": 1, "title": "사례 사실표", "retrieved": True},
         {"id": "eano-2021#05", "level": 3, "title": "EANO guidelines", "source_url": "https://example.org/e", "retrieved": True}]
SECTIONS = {"case_facts": "요약 문장입니다. [L1-ReMIND-013#01 | L1]\n### 진단\n- **IDH** 변이: 예 [L1-ReMIND-013#02 | L1]\n- 크기 [L1-ReMIND-013#01 | L1] [L1-ReMIND-013#02 | L1]\n"
                          "| 항목 | 값 |\n|---|---|\n| 반구 | 오른쪽 [L1-ReMIND-013#01 | L1] |",
            "general": "- 가이드라인 설명 [eano-2021#05 | L3]\n- 알 수 없음 [ghost#01 | L2]", "not_available": "해당 없음"}

@pytest.fixture
def rp(page):
    page.set_content("<div id='out'></div>")
    page.add_script_tag(path=str(WEB / "answer_render.js"))
    return page

def render(pg, data):
    return pg.evaluate("""(d) => { const out = document.getElementById('out'); out.replaceChildren(); window.__cites = [];
        const srcs = window.CLRender.renderAnswer(document, out, d, (c) => window.__cites.push(c.id));
        return { srcs: srcs.map((s) => ({ n: s.n, key: s.key, chunks: s.chunks, known: s.known })) }; }""", data)

def test_tags_become_numbered_markers_and_dedupe(rp):
    r = render(rp, {"sections": SECTIONS, "citations": CITES})
    assert [(s["n"], s["key"], s["chunks"]) for s in r["srcs"][:2]] == [(1, "L1-ReMIND-013", ["L1-ReMIND-013#01", "L1-ReMIND-013#02"]), (2, "eano-2021", ["eano-2021#05"])]
    html = rp.inner_html("#out")
    assert "[L1-ReMIND-013" not in html and "| L1]" not in html            # raw tags are gone
    facts = rp.locator(".part.sec-facts")
    assert facts.locator("button.cite").all_inner_texts()[:2] == ["1", "1"]
    assert facts.locator("li").nth(1).locator("button.cite").count() == 1     # two adjacent tags of one document show one marker
    assert facts.locator("div.h").inner_text() == "진단" and facts.locator("strong").inner_text() == "IDH"
    assert facts.locator("table th").all_inner_texts() == ["항목", "값"] and facts.locator("table td").count() == 2
    assert rp.locator(".part.sec-general button.cite").first.inner_text() == "2"

def test_marker_click_and_unknown_tag(rp):
    render(rp, {"sections": SECTIONS, "citations": CITES})
    rp.locator(".part.sec-general button.cite").first.click()
    rp.locator(".part.sec-facts li").first.locator("button.cite").click()
    assert rp.evaluate("window.__cites") == ["eano-2021#05", "L1-ReMIND-013#02"]
    unk = rp.locator("button.cite.unk")
    assert unk.count() == 1 and unk.is_disabled() and unk.get_attribute("data-cid") == "ghost#01"
    assert rp.evaluate("window.CLRender.collectSources(['x [zzz#01 | L2]'], []).length") == 1

def keys(pg):
    return [d.get_attribute("data-key") for d in pg.locator(".flow > .part").element_handles()]
def test_single_flow_no_section_boxes_and_empty_hidden(rp):
    render(rp, {"sections": SECTIONS, "citations": CITES})
    assert rp.locator("details, summary, .slab, .ss").count() == 0 and rp.locator(".flow").count() == 1     # no boxes, headers or collapsing
    assert "사례 사실" not in rp.inner_text("#out") and "General Explanation" not in rp.inner_text("#out")
    assert keys(rp) == ["case_facts", "general"]                                                        # 해당 없음 is hidden
    render(rp, {"sections": {"case_facts": "", "general": "- 일반 [eano-2021#05 | L3]", "not_available": "- 생존 기간은 데이터에 없습니다."}, "citations": CITES})
    assert keys(rp) == ["general", "not_available"]
    assert rp.locator(".part.sec-na").inner_text() == "생존 기간은 데이터에 없습니다." and rp.locator(".part.sec-na .caselabel").count() == 0
    render(rp, {"sections": None, "answer": "그냥 **답변**입니다. [eano-2021#05 | L3]", "citations": CITES})   # no sections: plain blocks
    assert rp.locator("#out strong").inner_text() == "답변" and rp.locator("button.cite").count() == 1
def test_order_follows_answer_and_case_label_only_when_linked(rp):
    concept = {"general": "T1ce는 조영제가 모인 곳이 밝아요. [eano-2021#05 | L3]", "case_facts": "이 증례는 조영증강이 없어요. [L1-ReMIND-013#01 | L1]", "not_available": ""}
    render(rp, {"sections": concept, "citations": CITES})              # concept question: general first, numbering follows display order
    assert keys(rp) == ["general", "case_facts"]
    assert rp.locator(".part.sec-general button.cite").inner_text() == "1" and rp.locator(".part.sec-facts button.cite").inner_text() == "2"
    assert rp.locator(".part.sec-facts.linked .caselabel").inner_text() == "이 증례에서는" and rp.locator(".caselabel").count() == 1
    case_q = {"case_facts": concept["case_facts"], "general": concept["general"], "not_available": ""}
    render(rp, {"sections": case_q, "citations": CITES})               # case question: facts first, no label
    assert keys(rp) == ["case_facts", "general"] and rp.locator(".caselabel").count() == 0
    na_first = {"not_available": "예후는 이 데이터에 없습니다.", "case_facts": concept["case_facts"], "general": ""}
    render(rp, {"sections": na_first, "citations": CITES})
    assert keys(rp) == ["not_available", "case_facts"] and rp.locator(".caselabel").count() == 0
def test_markers_keep_level_classes(rp):
    render(rp, {"sections": SECTIONS, "citations": CITES})
    assert rp.locator(".part.sec-facts button.cite.case").count() > 0
    assert rp.locator(".part.sec-facts button.cite.lit").count() == 0 and rp.locator(".part.sec-general button.cite.lit").count() >= 1
def test_offer_lines_carry_no_tags_and_come_last(rp):
    secs = {"case_facts": "이 증례는 조영증강이 없습니다. [L1-ReMIND-013#01 | L1]\n원하시면 종양을 화면에서 보여 드릴까요? [VIEWER-STATE | L1]",
            "general": "", "not_available": ""}
    render(rp, {"sections": secs, "citations": CITES})
    offer = rp.locator(".flow > p.offer")
    assert offer.inner_text() == "원하시면 종양을 화면에서 보여 드릴까요?" and offer.locator("button").count() == 0
    assert rp.locator("button.cite").count() == 1 and rp.locator("button.cite.unk").count() == 0       # only the fact is cited
    mixed = {"case_facts": "이 증례는 조영증강이 없습니다. 화면에서 보여 드릴까요? [L1-ReMIND-013#01 | L1]", "general": "", "not_available": ""}
    render(rp, {"sections": mixed, "citations": CITES})
    assert rp.locator(".part button.cite").count() == 1 and rp.locator("p.offer").inner_text() == "화면에서 보여 드릴까요?"
    assert rp.locator(".part").inner_text().startswith("이 증례는 조영증강이 없습니다.")
    facts = {"case_facts": "종양 부피는 35.3 mL이고 화면에서 보여 드릴 수 있습니다. [L1-ReMIND-013#01 | L1]", "general": "", "not_available": ""}
    render(rp, {"sections": facts, "citations": CITES})              # a fact is not an offer
    assert rp.locator("p.offer").count() == 0 and rp.locator("button.cite").count() == 1
def test_agent_text_is_never_html(rp):
    evil = "<img src=x onerror=\"window.__pwn=1\"> <script>window.__pwn=2</script> **<b>x</b>** [eano-2021#05 | L3]"
    render(rp, {"sections": {"case_facts": "- " + evil, "general": "해당 없음", "not_available": "해당 없음"}, "citations": CITES})
    assert rp.locator("#out img, #out script, #out b").count() == 0
    assert "<img" in rp.inner_text("#out") and rp.evaluate("window.__pwn") is None
    src = (WEB / "answer_render.js").read_text(encoding="utf-8")
    assert "innerHTML" not in src.replace("never innerHTML", "")

def test_markers_are_plain_numbers(rp):
    render(rp, {"sections": SECTIONS, "citations": CITES})
    assert rp.locator(".note").count() == 0 and rp.locator("button.cite").first.inner_text() == "1"
def test_offer_paragraph_renders_bold_and_fact_with_screen_words_keeps_tag(rp):            # (f)
    secs = {"case_facts": "이 증례는 조영증강이 없습니다. [L1-ReMIND-013#01 | L1]\n원하시면 **종양**을 화면에서 보여 드릴까요?", "general": "", "not_available": ""}
    render(rp, {"sections": secs, "citations": CITES})
    offer = rp.locator(".flow > p.offer")
    assert offer.inner_text() == "원하시면 종양을 화면에서 보여 드릴까요?" and offer.locator("strong").inner_text() == "종양" and "**" not in offer.inner_text()
    fact = {"case_facts": "이 증례는 **조영증강이 없어서** 화면에 보여 드릴 부위가 없습니다. [L1-ReMIND-013#03 | L1]", "general": "", "not_available": ""}
    render(rp, {"sections": fact, "citations": CITES})
    assert rp.locator("p.offer").count() == 0 and rp.locator(".part button.cite").count() == 1 and rp.locator(".part strong").inner_text() == "조영증강이 없어서"
def test_marker_numbers_dedupe_per_block_and_tooltip_names_chunk(rp):                     # (g)
    secs = {"case_facts": "첫째 설명입니다. [L1-ReMIND-013#01 | L1] 둘째 설명입니다. [L1-ReMIND-013#01 | L1]\n\n새 문단입니다. [L1-ReMIND-013#01 | L1]\n\n"
                          "부피는 35.3 mL입니다. [L1-ReMIND-013#01 | L1] 좌표는 12.5입니다. [L1-ReMIND-013#01 | L1]",
            "general": "", "not_available": ""}
    render(rp, {"sections": secs, "citations": CITES})
    ps = rp.locator(".part p")
    assert [ps.nth(i).locator("button.cite").count() for i in range(3)] == [1, 1, 2]      # repeats dropped inside a block, kept in a sentence with a number
    b = ps.nth(0).locator("button.cite")
    assert b.inner_text() == "1" and b.get_attribute("title") == "출처 1 · L1-ReMIND-013#01"
    two = {"case_facts": "근거가 둘입니다. [L1-ReMIND-013#01 | L1] [L1-ReMIND-013#02 | L1]", "general": "", "not_available": ""}
    render(rp, {"sections": two, "citations": CITES})
    cites = rp.locator("button.cite")
    assert cites.all_inner_texts() == ["1", "1"] and [cites.nth(i).get_attribute("title") for i in range(2)] == ["출처 1 · L1-ReMIND-013#01", "출처 1 · L1-ReMIND-013#02"]
    cites.nth(1).click()
    assert rp.evaluate("window.__cites") == ["L1-ReMIND-013#02"]
    assert not any(ch in rp.inner_text("#out") for ch in "①②③")
