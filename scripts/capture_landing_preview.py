"""One-off: capture the real ReMIND-013_pre 3D scene as neuropath_web/landing-preview.webp (<=150 KB). Needs playwright + Pillow."""
import io, subprocess, sys, time, socket
from pathlib import Path
from PIL import Image
from playwright.sync_api import sync_playwright
WEB = Path(__file__).resolve().parents[1] / "neuropath_web"
OUT = WEB / "landing-preview.webp"
s = socket.socket(); s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]; s.close()
srv = subprocess.Popen([sys.executable, "-m", "http.server", str(port), "--bind", "127.0.0.1"], cwd=WEB, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
time.sleep(1)
try:
    with sync_playwright() as p:
        b = p.chromium.launch(args=["--use-angle=swiftshader", "--enable-unsafe-swiftshader", "--ignore-gpu-blocklist"])
        ctx = b.new_context(viewport={"width": 1500, "height": 900}, device_scale_factor=1)
        ctx.add_init_script("localStorage.setItem('cl.tour.v1', JSON.stringify({v:99,state:'done'}))")
        pg = ctx.new_page(); pg.goto(f"http://127.0.0.1:{port}/index.html?case=ReMIND-013_pre")
        pg.wait_for_function("() => window.NP && window.NP.C && window.NP.C.name === 'ReMIND-013_pre' && document.getElementById('loading').style.display === 'none'", timeout=120000)
        pg.wait_for_timeout(2500)
        # hide the viewer overlay buttons/toolbars so only the scene remains
        pg.add_style_tag(content=".ov,.seg3,.p-fsBtn,.p-viewBtns,.p-toolbar,.p-loading{display:none!important}")
        pg.wait_for_timeout(800)
        png = pg.locator("#workspace .pane.active .p-view").screenshot()
        b.close()
finally:
    srv.terminate()
im = Image.open(io.BytesIO(png)).convert("RGB")
w, h = im.size
import numpy as np
a = np.asarray(im).astype(int); bg = a[5, 5]
mask = (abs(a - bg).sum(axis=2) > 90); mask[:, int(w * .85):] = False   # ignore the orientation letters at the right edge
ys, xs = np.where(mask)
cx, cy = (xs.min() + xs.max()) // 2, (ys.min() + ys.max()) // 2
bh = min(h, int((ys.max() - ys.min()) * 1.25)); bw = bh * 4 // 3
pad = Image.new("RGB", (w + 2 * bw, h + 2 * bh), tuple(int(v) for v in bg)); pad.paste(im, (bw, bh))   # pad so the brain stays centred
l = cx - bw // 2 + bw; t = cy - bh // 2 + bh
im = pad.crop((l, t, l + bw, t + bh)).resize((1200, 900), Image.LANCZOS)
for q in (82, 74, 66, 58, 50, 40):
    im.save(OUT, "WEBP", quality=q, method=6)
    if OUT.stat().st_size <= 150 * 1024: break
print(OUT, OUT.stat().st_size, q)
