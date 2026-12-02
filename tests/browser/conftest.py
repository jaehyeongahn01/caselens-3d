"""Playwright fixtures: serve neuropath_web/ over HTTP and give a page that records console errors."""
import socket, subprocess, sys, time, urllib.request
from pathlib import Path
import pytest

pytest.importorskip("playwright")
from playwright.sync_api import sync_playwright

WEB = Path(__file__).resolve().parents[2] / "neuropath_web"

def _free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]

@pytest.fixture(scope="session")
def web_url():
    port = _free_port()
    proc = subprocess.Popen([sys.executable, "-m", "http.server", str(port), "--bind", "127.0.0.1"],
                            cwd=WEB, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    url = f"http://127.0.0.1:{port}/"
    for _ in range(100):
        try:
            urllib.request.urlopen(url, timeout=0.5); break
        except OSError:
            time.sleep(0.1)
    yield url
    proc.terminate(); proc.wait()

@pytest.fixture(scope="session")
def browser():
    with sync_playwright() as p:
        try:
            b = p.chromium.launch(args=["--use-angle=swiftshader", "--enable-unsafe-swiftshader", "--ignore-gpu-blocklist"])
        except Exception as e:   # browser binary not installed
            pytest.skip(f"chromium not available: {e}")
        yield b
        b.close()

TOUR_OFF = "localStorage.setItem('cl.tour.v1', JSON.stringify({v:99,state:'done'}))"   # the guided tour must not cover the UI in other tests
TOUR_OFF = "localStorage.setItem('cl.tour.v1', JSON.stringify({v:99,state:'done'}))"   # the guided tour must not cover the UI in other tests
@pytest.fixture
def page(browser):
    ctx = browser.new_context(viewport={"width": 1500, "height": 900})
    ctx.add_init_script(TOUR_OFF)
    ctx.add_init_script(TOUR_OFF)
    pg = ctx.new_page()
    pg.errors = []
    pg.on("console", lambda m: m.type == "error" and pg.errors.append(m.text))
    pg.on("pageerror", lambda e: pg.errors.append(str(e)))
    yield pg
    ctx.close()

@pytest.fixture
def fresh_page(browser):
    """A first-time visitor: no tour flag in localStorage."""
    ctx = browser.new_context(viewport={"width": 1500, "height": 900})
    pg = ctx.new_page()
    pg.errors = []
    pg.on("console", lambda m: m.type == "error" and pg.errors.append(m.text))
    pg.on("pageerror", lambda e: pg.errors.append(str(e)))
    yield pg
    ctx.close()
@pytest.fixture
def fresh_page(browser):
    """A first-time visitor: no tour flag in localStorage."""
    ctx = browser.new_context(viewport={"width": 1500, "height": 900})
    pg = ctx.new_page()
    pg.errors = []
    pg.on("console", lambda m: m.type == "error" and pg.errors.append(m.text))
    pg.on("pageerror", lambda e: pg.errors.append(str(e)))
    yield pg
    ctx.close()
def wait_case(pg, name, timeout=120000):
    pg.wait_for_function("(n) => window.NP && window.NP.C && window.NP.C.name === n && "
                         "document.getElementById('loading').style.display === 'none'", arg=name, timeout=timeout)
def pytest_configure(config):
    config.addinivalue_line("markers", "bedrock: uses the real AWS Bedrock model (skipped without credentials)")

def open_panels(pg):
    """The case panel sections are collapsed by default; tests that click inside them open all of them first."""
    pg.evaluate("document.querySelectorAll('details.sec').forEach((d) => { d.open = true; })")
