"""Landing page: content, lightweight, start button opens the workspace; `/` routing on the real backend."""
import httpx
from pathlib import Path
from .conftest import wait_case
from .test_backend_e2e import backend  # noqa: F401  (fixture)
ROOT = Path(__file__).resolve().parents[2]
SHOTS = ROOT / ".agents" / "tasks" / "caselens-build" / "landing-tour"
def test_landing_content_and_weight(page, web_url):
    reqs = []
    page.on("request", lambda r: reqs.append(r.url))
    page.goto(web_url + "landing.html"); page.wait_for_load_state("load")
    t = page.inner_text("body")
    for s in ("CaseLens 3D", "Explore the Case.", "Understand the Brain.", "실제 뇌 MRI 증례를 3D로 탐색하고 AI와 함께 학습하세요.", "증례 학습 시작", "교육·연구용", "CC BY 4.0"):
        assert s in t, s
    assert page.evaluate("() => { const i = document.querySelector('img'); return i.complete && i.naturalWidth > 0; }")
    assert not any(("/data/" in u or "three.min.js" in u) for u in reqs) and not page.errors
    assert (ROOT / "neuropath_web" / "landing-preview.webp").stat().st_size <= 150 * 1024
    SHOTS.mkdir(parents=True, exist_ok=True)
    page.screenshot(path=str(SHOTS / "landing-desktop.png"))
    page.set_viewport_size({"width": 390, "height": 800}); page.wait_for_timeout(200)
    assert page.evaluate("() => document.documentElement.scrollWidth <= innerWidth")
    page.screenshot(path=str(SHOTS / "landing-narrow.png"), full_page=True)
def test_start_button_opens_workspace(page, web_url):
    page.goto(web_url + "landing.html")
    page.click("text=증례 학습 시작")
    page.wait_for_url("**/index.html")
    wait_case(page, "ReMIND-013_pre")
def test_backend_root_serves_landing_and_case_link_serves_workspace(page, backend):  # noqa: F811
    assert "Explore the Case." in httpx.get(backend + "/").text
    assert 'id="workspace"' in httpx.get(backend + "/?case=ReMIND-013_pre").text
    assert 'id="workspace"' in httpx.get(backend + "/?adv=1").text
    assert httpx.get(backend + "/index.html").status_code == 200
    page.goto(backend + "/"); page.click("text=증례 학습 시작"); wait_case(page, "ReMIND-013_pre")
    page.goto(backend + "/?case=ReMIND-013_pre"); wait_case(page, "ReMIND-013_pre")
    assert page.evaluate("() => !document.getElementById('clTour') || document.getElementById('clTour').style.display === 'none'")
