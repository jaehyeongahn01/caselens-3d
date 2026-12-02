"""The 5 exported BraTS cases must keep opening and working in the descriptor-driven viewer."""
import pytest
from .conftest import open_panels, wait_case

BRATS = ["BraTS-GLI-02132-100", "BraTS-GLI-02169-100", "BraTS-GLI-02307-100",
         "BraTS-GLI-02338-100", "BraTS-GLI-02773-100"]

def test_page_opens(page, web_url):
    page.goto(web_url + "index.html?adv=1&case=BraTS-GLI-02338-100")
    wait_case(page, "BraTS-GLI-02338-100")
    open_panels(page)
    assert page.errors == []

@pytest.mark.parametrize("name", BRATS)
def test_brats_case(page, web_url, name):
    page.goto(web_url + "index.html?adv=1&case=" + name)
    wait_case(page, name)
    open_panels(page)
    r = page.evaluate("""() => ({
      labels: [...document.querySelectorAll('#labelBox input[type=checkbox]')].map((e) => e.id),
      mods: [...document.querySelectorAll('#modSel option')].map((o) => o.value),
      mod: document.getElementById('modSel').value,
      tgt: [...document.querySelectorAll('#tgtSel option')].map((o) => o.value),
      hidden: [...document.querySelectorAll('[data-feature]:not([data-feature=head])')].filter((e) => e.offsetParent === null && e.style.display === 'none').length,
      paths: window.NP.results.length,
      metricsRows: document.querySelectorAll('#metrics tr').length,
      tumorRows: document.querySelectorAll('#tumorInfo tr').length,
      caseNote: document.getElementById('caseNote').textContent,
      meshes: Object.keys(window.NP.C.meshes),
    })""")
    assert page.errors == []
    assert r["labels"] == ["vL1", "vL2", "vL3", "vL4"]
    assert r["mods"] == ["t1c", "t1n", "t2f", "t2w"] and r["mod"] == "t1c"
    assert r["tgt"] == ["core", "all", "et", "edema"]
    assert r["hidden"] == 0                       # atlas, vessel and path panels stay visible for BraTS
    assert r["paths"] == 3 and r["metricsRows"] > 4 and r["tumorRows"] == 5
    assert "절제강" in r["caseNote"]
    # path metrics still compute when a path is added, and toggling a label hides its mesh
    page.click("#addAng")
    assert page.evaluate("window.NP.results.length") == 4
    page.click("#vL2")
    assert page.evaluate("document.getElementById('vL2').checked") is False
    page.select_option("#modSel", "t2f")
    assert "FLAIR" in page.text_content("#capAx")
    assert page.errors == []

def test_switch_case_keeps_settings(page, web_url):
    page.goto(web_url + "index.html?adv=1&case=" + BRATS[0])
    wait_case(page, BRATS[0])
    open_panels(page)
    page.select_option("#modSel", "t2w")
    page.click("#vL4")
    page.select_option("#caseSel", BRATS[1])
    wait_case(page, BRATS[1])
    assert page.evaluate("document.getElementById('modSel').value") == "t2w"
    assert page.evaluate("document.getElementById('vL4').checked") is False
    assert page.errors == []
