"""ReMIND-013 pre and intra load in the viewer, switch, and hide the BraTS-only panels."""
from .conftest import open_panels, wait_case
STATE = """() => ({
  mods: [...document.querySelectorAll('#modSel option')].map((o) => o.dataset.canonical),
  modText: [...document.querySelectorAll('#modSel option')].map((o) => o.textContent),
  labels: [...document.querySelectorAll('#labelBox label')].map((e) => e.textContent.trim()),
  panels: [...document.querySelectorAll('[data-feature]:not([data-feature=head])')].every((e) => e.style.display === 'none'),
  headPanel: document.querySelector('[data-feature=head]').style.display !== 'none',
  banner: document.getElementById('noteBanner').textContent,
  sib: [...document.querySelectorAll('#sibBox button')].map((b) => [b.dataset.sib, b.disabled]),
  caseSel: document.getElementById('caseSel').value,
  cnt: window.NP.C.cnt, meshes: Object.keys(window.NP.C.meshes).filter((k) => window.NP.C.meshes[k]),
  paths: window.NP.results.length,
})"""
def test_013_pre_and_intra(page, web_url):
    page.goto(web_url + "index.html?case=ReMIND-013_pre")
    wait_case(page, "ReMIND-013_pre")
    open_panels(page)
    r = page.evaluate(STATE)
    assert page.errors == []
    assert r["mods"] == ["t1ce", "t1", "t2", "flair"]
    assert r["modText"][1] == "T1 (MP2RAGE)"
    assert r["labels"] == ["1 대뇌", "2 뇌실", "3 종양"]
    assert r["panels"] and r["headPanel"] and r["paths"] == 0
    assert "brain shift" in r["banner"] and "보정되지 않았" in r["banner"]
    assert r["sib"] == [["ReMIND-013_pre", True], ["ReMIND-013_intra", False]]
    assert {"brain", "head", "L1", "L2", "L3"} <= set(r["meshes"])
    assert 34000 < r["cnt"]["3"] < 36500
    assert page.evaluate("window.NP.head.visible") is False
    page.check("#vHead")
    page.fill("#headOp", "30"); page.dispatch_event("#headOp", "input")
    assert page.evaluate("[window.NP.head.visible, window.NP.head.material.opacity]") == [True, 0.3]
    page.uncheck("#vHead")
    assert page.evaluate("window.NP.head.visible") is False
    # switch to intra through the sibling button
    page.click("#sibBox button[data-sib=ReMIND-013_intra]")
    wait_case(page, "ReMIND-013_intra")
    r = page.evaluate(STATE)
    assert page.errors == []
    assert r["mods"] == ["t1", "flair", "t2_blade"] and "t1ce" not in r["mods"]
    assert r["labels"] == ["1 잔존 종양"] and r["caseSel"] == "ReMIND-013_intra"
    assert r["panels"] and "T1ce가 없어요" in r["banner"]
    assert 3500 < r["cnt"]["1"] < 5000
    assert r["sib"] == [["ReMIND-013_pre", False], ["ReMIND-013_intra", True]]
    page.click("#sibBox button[data-sib=ReMIND-013_pre]")
    wait_case(page, "ReMIND-013_pre")
    assert page.errors == []
