"""A synthetic byte_brain case with its own descriptor: labels, modalities, notes and hidden feature panels."""
import json
import numpy as np
from dataclasses import replace
from neuropath3d.descriptor import BRATS, Descriptor, Label, Modality
from neuropath3d.export_web import b64gz, pack_labels
from .conftest import wait_case

def synthetic_case():
    n = 24
    brain = np.zeros((n, n, n), np.uint8); brain[3:21, 3:21, 3:21] = 1
    seg = np.where(brain > 0, 1, 0).astype(np.uint8)
    seg[8:11, 8:11, 8:11] = 2
    seg[12:17, 12:17, 12:17] = 3
    lab, br = pack_labels(seg, brain, "byte_brain")
    desc = Descriptor(
        dataset="remind", lab_format="byte_brain", case_id="SYN-1_pre", patient_id="SYN-1", timepoint="pre",
        title="합성 증례 수술 전", notes=["헤더 기준 정렬이며 brain shift는 보정되지 않았습니다."],
        siblings=["SYN-1_pre", "SYN-1_intra"],
        modalities=[Modality("t1c", "t1ce", "T1ce"), Modality("flair", "flair", "FLAIR", "2D 5 mm, z 해상도 낮음")],
        default_modality="t1ce",
        labels=[Label(1, "cerebrum", "대뇌", "#a0a0a0", 0.2, "structure"),
                Label(2, "ventricles", "뇌실", "#3399ff", 0.5, "structure"),
                Label(3, "tumor", "종양", "#ff3b30", 0.9, "tumor")],
        focus={"default": "all", "groups": {"all": ["tumor"]}},
        features={"atlas": False, "vessel": False, "paths": False, "head": True}).validate()
    vol = b64gz((np.arange(n ** 3) % 256).astype(np.uint8))
    stats = {str(l): {"volume_ml": float((seg == l).sum()) / 1000, "surface_mm2": 100.0} for l in (1, 2, 3)}
    return dict(name="SYN-1_pre", meta=desc.to_dict(), dims=[n, n, n], origin=[0.0, 0.0, 0.0], spacing=[1.0, 1.0, 1.0],
                lab=b64gz(lab), brain=b64gz(br), vols={"t1c": vol, "flair": vol},
                meshes={"brain": None, "L1": None, "L2": None, "L3": None}, stats=stats)

def test_byte_brain_case(page, web_url):
    page.goto(web_url + "index.html?adv=1&case=BraTS-GLI-02338-100")
    wait_case(page, "BraTS-GLI-02338-100")
    page.evaluate("""(d) => {
      window.NP_DATA = window.NP_DATA || {}; window.NP_DATA[d.name] = d;
      const o = document.createElement('option'); o.value = d.name; o.textContent = d.name;
      const s = document.getElementById('caseSel'); s.appendChild(o); s.value = d.name;
      s.dispatchEvent(new Event('change'));
    }""", synthetic_case())
    wait_case(page, "SYN-1_pre")
    r = page.evaluate("""() => ({
      labels: [...document.querySelectorAll('#labelBox label')].map((e) => e.textContent.trim()),
      mods: [...document.querySelectorAll('#modSel option')].map((o) => o.textContent),
      tgt: [...document.querySelectorAll('#tgtSel option')].map((o) => o.value),
      shown: [...document.querySelectorAll('[data-feature]:not([data-feature=head])')].filter((e) => e.style.display !== 'none').length,
      banner: document.getElementById('noteBanner').textContent,
      bannerShown: document.getElementById('noteBanner').style.display !== 'none',
      target: window.NP.target, results: window.NP.results.length,
      cnt: window.NP.C.cnt, cursor: document.getElementById('cursorInfo').textContent,
      src: document.getElementById('srcCase').textContent,
    })""")
    assert page.errors == []
    assert r["labels"] == ["1 대뇌", "2 뇌실", "3 종양"]
    assert r["mods"] == ["T1ce", "FLAIR (2D 5 mm, z 해상도 낮음)"]
    assert r["tgt"] == ["all"] and r["shown"] == 0 and r["results"] == 0
    assert r["bannerShown"] and "brain shift" in r["banner"] and r["src"].startswith("합성 증례")
    assert r["cnt"] == {"1": 18 ** 3 - 27 - 125, "2": 27, "3": 125}
    assert r["target"] == [14, 14, 14] and "라벨 3 종양" in r["cursor"]
    # back to BraTS: panels return, BraTS labels rebuilt
    page.select_option("#caseSel", "BraTS-GLI-02338-100")
    wait_case(page, "BraTS-GLI-02338-100")
    assert page.evaluate("[...document.querySelectorAll('[data-feature]:not([data-feature=head])')].every((e) => e.style.display !== 'none')")
    assert page.evaluate("[...document.querySelectorAll('#labelBox input')].map((e) => e.id)") == ["vL1", "vL2", "vL3", "vL4"]
    assert page.errors == []
