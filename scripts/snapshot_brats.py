"""Snapshot the 5 exported BraTS viewer files into tests/golden/brats_<case>.json.
Records dims, origin, spacing, SHA-1 of decoded lab/volumes, stats and mesh nv/nf.
Usage: python scripts/snapshot_brats.py"""
import base64, gzip, hashlib, json, re, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
DATA = ROOT / "neuropath_web" / "data"
GOLD = ROOT / "tests" / "golden"
def sha(b64):
    return hashlib.sha1(gzip.decompress(base64.b64decode(b64))).hexdigest()
def load_js(path):
    txt = path.read_text()
    m = re.match(r"window\.NP_DATA=window\.NP_DATA\|\|\{\};window\.NP_DATA\[.*?\]=(.*);$", txt, re.S)
    return json.loads(m.group(1))
def snapshot(d):
    return dict(name=d["name"], dims=d["dims"], origin=d["origin"], spacing=d["spacing"],
                lab_sha1=sha(d["lab"]), vols_sha1={k: sha(v) for k, v in d["vols"].items()},
                stats=d["stats"],
                meshes={k: (None if m is None else dict(nv=m["nv"], nf=m["nf"])) for k, m in d["meshes"].items()})
def main():
    GOLD.mkdir(parents=True, exist_ok=True)
    for p in sorted(DATA.glob("BraTS-*.js")):
        s = snapshot(load_js(p))
        (GOLD / f"brats_{p.stem}.json").write_text(json.dumps(s, indent=1, sort_keys=True))
        print("saved", p.stem)
if __name__ == "__main__":
    main()
