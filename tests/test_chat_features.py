"""Chat panel features, backend side: document endpoint (source click) and suggested-question rules."""
import pytest
from fastapi.testclient import TestClient
from caselens_server.server import create_app
from caselens_server.suggestions import suggest
HOST = "http://127.0.0.1:8000"
@pytest.fixture(scope="module")
def c():
    return TestClient(create_app(port=8000), base_url=HOST)
def test_known_chunk_returns_text_with_highlight(c):
    r = c.get("/api/document/eano-2021%2305")           # '#' must be percent-encoded in a URL path
    assert r.status_code == 200
    d = r.json()
    assert d["kind"] == "full_text" and d["level"] == 3 and d["licence"] == "CC BY 4.0" and d["source_url"].startswith("https://")
    a, b = d["highlight"]
    assert 0 <= a < b <= len(d["text"]) and d["text"][a:b].strip()
def test_fact_sheet_has_generated_note(c):
    d = c.get("/api/document/L1-ReMIND-013%2301").json()
    assert d["kind"] == "fact_sheet" and d["level"] == 1 and "임상 기록이 아닙니다" in d["note"]
    assert "ReMIND-013" in d["text"] and d["highlight"]
def test_image_stats_describe_the_computation(c):
    d = c.get("/api/document/IMG-ReMIND-013_intra").json()
    assert d["kind"] == "image_stats" and "분할 마스크" in d["text"] and "mL" in d["text"] and d["highlight"] is None
def test_quote_only_doc_has_no_text(c):
    for doc in ("who-cns5-summary", "cimpact-update12"):
        d = c.get("/api/document/" + doc).json()
        assert d["quote_only"] is True and d["text"] is None and d["source_url"].startswith("https://")
def test_unknown_ids_are_404(c):
    for i in ("nope", "eano-2021%2399", "IMG-ReMIND-999_pre", "IMG-..", "L1-ReMIND-013%2F..", "%2e%2e%2fREADME", "eano-2021%23%23", "a" * 200):
        assert c.get("/api/document/" + i).status_code == 404, i
def test_host_and_origin_guard(c):
    assert c.get("/api/document/eano-2021", headers={"Origin": "http://evil.example"}).status_code == 403
    assert c.get("/api/document/eano-2021", headers={"Host": "evil.example"}).status_code == 403
    assert c.get("/api/suggestions/ReMIND-013_pre", headers={"Origin": "http://evil.example"}).status_code == 403
    assert c.get("/api/document/eano-2021", headers={"Origin": HOST}).status_code == 200
def test_every_indexed_chunk_is_served(c):
    from caselens_server.documents import Registry
    reg = Registry()
    assert len(reg.chunks) == 230
    for cid in list(reg.chunks)[::17]:
        assert c.get("/api/document/" + cid.replace("#", "%23")).status_code == 200
ROWS = {
    "ReMIND-013": {"Histopathology": "Astrocytoma", "IDH-mutant": "Yes", "1p/19q-codeleted": "No", "Enhancement": "No"},
    "ReMIND-066": {"Histopathology": "Glioblastoma", "IDH-mutant": "No", "1p/19q-codeleted": "No", "Enhancement": "Yes"},
    "ReMIND-110": {"Histopathology": "Oligodendroglioma", "IDH-mutant": "Yes", "1p/19q-codeleted": "Yes", "Enhancement": "Yes"},
}
def texts(case, row):
    items = suggest(case, row)
    assert [i["kind"] for i in items] == ["fact", "general", "control"]
    return [i["text"] for i in items]
def test_suggestion_rules_per_case():
    assert texts("ReMIND-013_pre", ROWS["ReMIND-013"]) == ["이 증례에서 확인된 진단 정보는?", "IDH 변이는 무엇을 뜻하나요?", "종양을 위쪽에서 보여 줘"]
    assert texts("ReMIND-066_pre", ROWS["ReMIND-066"]) == ["이 증례에서 확인된 진단 정보는?", "교모세포종은 어떤 종양인가요?", "조영 증강 부위를 보여 줘"]
    assert texts("ReMIND-110_pre", ROWS["ReMIND-110"])[1:] == ["1p/19q 공동 결실은 무엇을 뜻하나요?", "조영 증강 부위를 보여 줘"]
    for k, row in ROWS.items():          # intra entries: remaining tumor
        t = texts(k + "_intra", row)
        assert t[0] == "수술 중 MRI에서 확인된 잔존 종양 정보는?" and t[2] == "남은 종양을 보여 줘"
    assert texts("BraTS-GLI-02132-100", None)[2] == "종양을 위쪽에서 보여 줘"
def test_suggestions_endpoint_follows_case(c):
    a = c.get("/api/suggestions/ReMIND-066_pre").json()["items"]
    b = c.get("/api/suggestions/ReMIND-013_intra").json()["items"]
    assert a[2]["text"] == "조영 증강 부위를 보여 줘" and b[2]["text"] == "남은 종양을 보여 줘"
    assert len(c.get("/api/suggestions/BraTS-GLI-02132-100").json()["items"]) == 3
