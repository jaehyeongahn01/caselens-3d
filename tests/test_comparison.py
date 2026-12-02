"""Stage 5: two-case comparison questions. Allowed patients come from the opened panels, case_id is mandatory in a
comparison, registry keeps the patient per citation id, the validator checks case attribution and the numeric-sentence rules."""
import pytest
from caselens_agent import agent as ag, config
from caselens_agent.prompts import system_prompt
from caselens_agent.tools import Ctx, ToolError, execute_tool
from test_agent import FakeBedrock, FakeViewer, StubRetriever, chunk, run, say, use
from test_retrieval import real_docs_retriever  # noqa: F401
A, B = "ReMIND-013_pre", "ReMIND-066_intra"
PANELS = {"left": A, "right": B}
def cctx(panels=PANELS, case_id=A, retriever=None):
    return Ctx(case_id=case_id, retriever=retriever or StubRetriever([chunk()]), viewer=FakeViewer(), panels=dict(panels), active="left")
# ---- tools
def test_allowed_patients_come_from_the_opened_panels():
    c = cctx()
    assert c.allowed_patients == {"ReMIND-013", "ReMIND-066"} and c.comparison and c.cases == PANELS
    single = cctx({"left": A, "right": "ReMIND-013_intra"})
    assert single.allowed_patients == {"ReMIND-013"} and not single.comparison
    assert not cctx({}).comparison
def test_case_id_outside_the_opened_cases_is_rejected():
    c = cctx()
    for tool in ("get_case_info", "get_tumor_statistics", "get_segmentation_labels", "search_case_documents"):
        inp = {"case_id": "ReMIND-110_pre"} | ({"query": "x"} if tool == "search_case_documents" else {})
        with pytest.raises(ToolError):
            run(execute_tool(tool, inp, c))
    run(execute_tool("get_tumor_statistics", {"case_id": B}, c))            # an opened case of the other patient is fine
def test_omitted_case_id_is_an_error_in_comparison_only():
    for tool, inp in (("get_case_info", {}), ("search_case_documents", {"query": "x"}), ("get_tumor_statistics", {}), ("get_segmentation_labels", {})):
        with pytest.raises(ToolError, match="case_id"):
            run(execute_tool(tool, inp, cctx()))
        run(execute_tool(tool, inp, cctx({"left": A})))                       # one patient: unchanged, the current case
def test_registry_stores_the_patient_per_citation_id():
    c = cctx()
    run(execute_tool("get_tumor_statistics", {"case_id": A}, c))
    run(execute_tool("get_tumor_statistics", {"case_id": B}, c))
    run(execute_tool("get_segmentation_labels", {"case_id": B}, c))
    run(execute_tool("search_medical_literature", {"query": "glioma"}, cctx()))
    assert c.registry[f"IMG-{A}"]["case"] == "ReMIND-013" and c.registry[f"IMG-{B}"]["case"] == "ReMIND-066"
    assert c.registry[f"SEG-{B}"]["case"] == "ReMIND-066"
    c2 = cctx(retriever=StubRetriever([chunk("L1-ReMIND-066#01"), chunk("L2-x#1", level=2)]))
    run(execute_tool("search_case_documents", {"query": "x", "case_id": B}, c2))
    assert c2.registry["L1-ReMIND-066#01"]["case"] == "ReMIND-066" and c2.registry["L2-x#1"]["case"] == ""
def test_get_case_info_uses_the_cases_own_patient():
    res = run(execute_tool("get_case_info", {"case_id": B}, cctx()))
    assert res["patient_id"] == "ReMIND-066" and res["siblings"] == ["ReMIND-066_pre", "ReMIND-066_intra"]
def test_rag_isolation_per_case(real_docs_retriever):                       # noqa: F811
    c = cctx(retriever=real_docs_retriever)
    for case, pat in ((A, "ReMIND-013"), (B, "ReMIND-066")):
        for tool, inp in (("search_case_documents", {"query": "IDH 변이 진단", "case_id": case, "top_k": 8}), ("get_case_info", {"case_id": case})):
            docs = run(execute_tool(tool, inp, c))["documents"]
            l1 = [d for d in docs if d["level"] == 1]
            assert (l1 or tool == "search_case_documents") and all(d["citation"].startswith(f"[L1-{pat}#") for d in l1), (tool, case)
    assert {i for i, v in c.registry.items() if v["level"] == 1 and v["case"] == "ReMIND-013"}.isdisjoint(
        {i for i, v in c.registry.items() if v["level"] == 1 and v["case"] == "ReMIND-066"})
# ---- validator
REG = {"X13#1": {"level": 1, "case": "ReMIND-013"}, "X66#1": {"level": 1, "case": "ReMIND-066"}, "G#1": {"level": 3, "case": ""},
       "VIEWER-STATE": {"level": 1, "case": ""}}
def facts(body):
    return "## 사례 사실 (Case Facts)\n" + body
def val(body, **kw):
    return ag.validate_answer(facts(body), REG, PANELS, comparison=True, **kw)
def test_other_patient_l1_tag_under_a_case_heading_is_detected():
    ok = "### 왼쪽 ReMIND-013_pre\n교모세포종입니다. [X13#1 | L1]\n\n### 오른쪽 ReMIND-066_intra\n성상세포종입니다. [X66#1 | L1]"
    assert val(ok) == []
    bad = ok.replace("성상세포종입니다. [X66#1 | L1]", "성상세포종입니다. [X13#1 | L1]")
    assert any("다른 환자" in e for e in val(bad))
    side_only = "### 오른쪽\n교모세포종입니다. [X13#1 | L1]"                 # 오른쪽 = ReMIND-066 through the panels
    assert any("ReMIND-066" in e and "다른 환자" in e for e in val(side_only))
    assert val("### 왼쪽\n교모세포종입니다. [X13#1 | L1]") == []
def test_comparison_summary_may_carry_both_patients_tags_and_neutral_tags_pass():
    assert val("### 비교\n왼쪽은 교모세포종입니다. [X13#1 | L1] 오른쪽은 성상세포종입니다. [X66#1 | L1]") == []
    assert val("### 왼쪽 ReMIND-013_pre\n지금 화면은 FLAIR입니다. [VIEWER-STATE | L1]") == []
    # after a case section, a heading without a case ends the attribution
    assert val("### 왼쪽 ReMIND-013_pre\n교모세포종입니다. [X13#1 | L1]\n\n### 비교\n오른쪽은 성상세포종입니다. [X66#1 | L1]") == []
def test_table_cell_attribution():
    ok = "| 항목 | 왼쪽 ReMIND-013_pre | 오른쪽 ReMIND-066_intra |\n|---|---|---|\n| 진단 | 교모세포종 [X13#1 | L1] | 성상세포종 [X66#1 | L1] |"
    assert val(ok) == []
    bad = ok.replace("성상세포종 [X66#1 | L1]", "성상세포종 [X13#1 | L1]")
    assert any("열에 다른 환자" in e for e in val(bad))
    swapped = ok.replace("교모세포종 [X13#1 | L1] | 성상세포종 [X66#1 | L1]", "교모세포종 [X66#1 | L1] | 성상세포종 [X13#1 | L1]")
    assert len([e for e in val(swapped) if "열에 다른 환자" in e]) == 2
    rows = "| 증례 | 진단 |\n|---|---|\n| 왼쪽 | 교모세포종 [X66#1 | L1] |"
    assert any("행에 다른 환자" in e for e in val(rows))
def test_attribution_is_not_checked_outside_comparison():
    bad = "### ReMIND-013_pre\n교모세포종입니다. [X66#1 | L1]"
    assert ag.validate_answer(facts(bad), REG, PANELS) == []
    assert any("다른 환자" in e for e in ag.validate_answer(facts(bad), REG, PANELS, comparison=True))
def test_numeric_sentence_rules_in_both_modes():
    para = "종양 부피는 35.3 mL입니다. 위치는 측두엽입니다. [X13#1 | L1]"
    assert ag.validate_answer(facts(para), REG) == []                                   # normal: block-level tag
    assert any("숫자 문장" in e for e in ag.validate_answer(facts(para), REG, comparison=True))
    assert ag.validate_answer(facts("종양 부피는 35.3 mL입니다. [X13#1 | L1] 위치는 측두엽입니다. [X13#1 | L1]"), REG, comparison=True) == []
    # normal mode still needs the paragraph-end tag, no L1 with L2/L3 in one block, and the L1 hedge check
    assert any("문단 끝" in e or "인용 태그" in e for e in ag.validate_answer(facts("종양 부피는 35.3 mL입니다."), REG))
    assert any("섞여" in e for e in ag.validate_answer(facts("종양 부피는 35.3 mL입니다. [X13#1 | L1] 일반 설명입니다. [G#1 | L3]"), REG))
    assert any("추측·해석" in e for e in ag.validate_answer(facts("종양 부피는 35.3 mL일 수 있습니다. [X13#1 | L1]"), REG))
    assert any("인용 태그" in e for e in ag.validate_answer(facts("| a | b |\n|---|---|\n| 부피 | 35.3 |"), REG))   # table rows keep their tags
def test_invented_citations_still_fail():
    assert any("검색되지 않은" in e for e in val("### 왼쪽 ReMIND-013_pre\n교모세포종입니다. [NOPE | L1]"))
    assert any("불일치" in e for e in val("### 왼쪽 ReMIND-013_pre\n교모세포종입니다. [X13#1 | L2]"))
# ---- prompt and loop
def test_prompt_is_case_aware_in_comparison():
    p = system_prompt(A, "ReMIND-013", PANELS, "left")
    assert "왼쪽 = ReMIND-013_pre, 오른쪽 = ReMIND-066_intra" in p and "case_id를 항상 명시" in p and "문장 안(문장 끝)" in p
    assert "현재 환자(ReMIND-013) 외" not in p
    one = system_prompt(A, "ReMIND-013", {"left": A, "right": "ReMIND-013_intra"}, "left")
    assert "현재 환자(ReMIND-013) 외" in one and "문단 끝 태그로 충분" in one
    assert "문단 끝 태그로 충분" in system_prompt(A, "ReMIND-013")
def test_comparison_gets_more_tool_rounds_and_single_keeps_eight():
    loop = [use("get_viewer_state", {}, i) for i in range(1, 14)]
    out = run(ag.run_agent(FakeBedrock(list(loop)), cctx(), "비교", []))
    assert out["steps"] == config.MAX_STEPS_COMPARE == 12
    out = run(ag.run_agent(FakeBedrock(list(loop)), cctx({"left": A}), "q", []))
    assert out["steps"] == config.MAX_STEPS == 8
def test_validator_gets_panels_and_flags_in_the_loop():
    txt = "## 사례 사실 (Case Facts)\n### 왼쪽 ReMIND-013_pre\n성상세포종입니다. [IMG-ReMIND-066_intra | L1]"
    script = [use("get_tumor_statistics", {"case_id": B}), say(txt), say(txt)]
    out = run(ag.run_agent(FakeBedrock(script), cctx(), "비교", []))
    assert out["validation"]["ok"] is False and any("다른 환자" in e for e in out["validation"]["errors"])
