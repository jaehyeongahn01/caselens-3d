"""Stage 0: decoded-case LRU (size 3), <script> cleanup after data load, chat body carries case_id + viewers, heap numbers."""
import json
import subprocess
from .conftest import wait_case
from .test_backend_e2e import backend, open_viewer  # noqa: F401
CASES = ["ReMIND-013_pre", "ReMIND-013_intra", "ReMIND-066_pre", "ReMIND-066_intra", "ReMIND-110_pre", "ReMIND-110_intra"]
def switch(pg, name):
    pg.select_option("#caseSel", name)
    wait_case(pg, name)
def test_lru_evicts_oldest_but_never_the_kept_key(page, web_url):
    page.goto(web_url + "index.html?case=ReMIND-013_pre")
    wait_case(page, "ReMIND-013_pre")
    r = page.evaluate("""() => {
      const c = window.CaseCache(3), o = [];
      c.put('a', 1); c.put('b', 2); c.put('c', 3);
      c.get('a');                                   // a is now newest; b is oldest
      c.put('d', 4); o.push(c.keys().join(''));     // b evicted
      c.put('e', 5, ['a']);                         // a kept even though it is the oldest; c evicted
      o.push(c.keys().join('')); o.push(c.size); o.push(c.has('b'));
      const k = window.CaseCache(1); k.put('x', 1, ['y']); k.put('z', 2, ['x']);   // keep list may exceed max: nothing kept is dropped
      o.push(k.keys().join(''));
      return o;
    }""")
    assert r[2] == 3 and r[3] is False
    assert r[0] == "cad" and r[1] == "ade" and r[4] == "xz"
def test_open_case_reuses_cache_removes_script_and_caps_at_three(page, web_url):
    loads = []
    page.on("request", lambda rq: rq.url.endswith(".js") and "/data/ReMIND" in rq.url and loads.append(rq.url.rsplit("/", 1)[1]))
    page.goto(web_url + "index.html?case=" + CASES[0])
    wait_case(page, CASES[0])
    for n in CASES[1:3] + [CASES[0]]:
        switch(page, n)
    assert loads == [f"{n}.js" for n in CASES[:3]]            # going back to 013_pre hit the cache: no new download
    assert page.evaluate("document.querySelectorAll('script[src^=\"data/ReMIND\"]').length") == 0
    for n in CASES[3:]:
        switch(page, n)
    keys = page.evaluate("window.NP.cache.keys()")
    assert len(keys) == 3 and keys[-1] == CASES[-1] and CASES[0] not in keys
    assert page.errors == []
def test_chat_body_has_case_id_and_viewers(page, backend):  # noqa: F811
    bodies = []
    def handle(route):
        bodies.append(json.loads(route.request.post_data)); route.fulfill(status=500, body="{}")
    page.route("**/api/agent/chat", handle)
    open_viewer(page, backend)
    page.wait_for_function("() => !document.getElementById('clChatInput').disabled", timeout=15000)
    page.fill("#clChatInput", "IDH는?"); page.press("#clChatInput", "Enter")
    page.wait_for_function("() => !document.getElementById('clChatInput').disabled", timeout=15000)
    assert bodies and bodies[0]["case_id"] == "ReMIND-013_pre" and bodies[0]["viewers"] == [{"id": "left", "case_id": "ReMIND-013_pre"}]
def renderer_rss_mb():
    """RSS of the largest Chromium renderer process (JS heap plus ArrayBuffers plus GPU-side copies held in that process)."""
    out = subprocess.run(["ps", "-axo", "rss=,command="], capture_output=True, text=True).stdout.splitlines()
    kb = [int(l.split(None, 1)[0]) for l in out if "--type=renderer" in l and "chrom" in l.lower()]
    return max(kb) / 1024 if kb else 0.0
def test_heap_with_cache_of_three(page, web_url):
    cdp = page.context.new_cdp_session(page)
    def measure(label):
        cdp.send("HeapProfiler.collectGarbage")
        js = cdp.send("Runtime.getHeapUsage")["usedSize"] / 1048576
        buf = page.evaluate("""() => { let n = 0; for (const k of window.NP.cache.keys()) { const c = window.NP.cache.get(k);
          for (const a of [c.lab, c.brain, ...Object.values(c.vols)]) n += a.byteLength;
          for (const m of Object.values(c.meshes)) if (m) n += m.v.byteLength + m.f.byteLength; } return n; }""") / 1048576
        rss = renderer_rss_mb()
        print(f"HEAP {label}: js_heap={js:.1f} MB, cached_arrays={buf:.1f} MB, renderer_rss={rss:.0f} MB")
        return js, buf, rss
    page.goto(web_url + "index.html?case=" + CASES[0])
    wait_case(page, CASES[0])
    m = [measure("1 case open")]
    for i, n in enumerate(CASES[1:], 2):
        switch(page, n)
        m.append(measure(f"{i} opened, cache={page.evaluate('window.NP.cache.size')} ({n})"))
    assert page.evaluate("window.NP.cache.size") == 3
    assert max(x[2] for x in m) < 2048                          # one tab stays far below a 2 GB renderer
