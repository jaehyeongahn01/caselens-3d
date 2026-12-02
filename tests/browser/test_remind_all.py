"""All 6 ReMIND entries load with zero console errors; FLAIR notes, T1ce availability, hidden panels."""
import pytest
from .conftest import wait_case
PAT = ["ReMIND-013", "ReMIND-066", "ReMIND-110"]
@pytest.mark.parametrize("patient", PAT)
@pytest.mark.parametrize("tp", ["pre", "intra"])
def test_remind_entry(page, web_url, patient, tp):
    name = f"{patient}_{tp}"
    page.goto(web_url + "index.html?case=" + name)
    wait_case(page, name)
    r = page.evaluate("""() => ({
      mods: [...document.querySelectorAll('#modSel option')].map((o) => [o.dataset.canonical, o.textContent]),
      labels: [...document.querySelectorAll('#labelBox label')].length,
      hidden: [...document.querySelectorAll('[data-feature]:not([data-feature=head])')].every((e) => e.style.display === 'none'),
      meshes: Object.keys(window.NP.C.meshes).filter((k) => window.NP.C.meshes[k]),
      mod0: document.getElementById('modSel').value,
    })""")
    assert page.errors == [] and r["hidden"]
    canon = [m[0] for m in r["mods"]]
    assert ("t1ce" in canon) == (tp == "pre")
    assert "head" in r["meshes"] and "brain" in r["meshes"]
    flair = [m[1] for m in r["mods"] if m[0] == "flair"][0]
    if tp == "pre" and patient != "ReMIND-013":
        assert "z 해상도 낮음" in flair
    else:
        assert "z 해상도" not in flair
    assert ("T1 (MP2RAGE)" in [m[1] for m in r["mods"]])
    assert r["labels"] == (({"ReMIND-110": 2}.get(patient, 3)) if tp == "pre" else 1)
    page.click("#sibBox button:not([disabled])")
    wait_case(page, f"{patient}_{'intra' if tp == 'pre' else 'pre'}")
    assert page.errors == []
