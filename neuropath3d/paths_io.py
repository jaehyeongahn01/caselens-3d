"""경로 집합을 JSON으로 저장하고 읽는다. Mode A(경로 고정) 실험에서 같은 경로를 모든 마스크에 적용하려면
경로가 파일로 고정되어 있어야 한다."""
import json
from pathlib import Path as FsPath
import numpy as np
from .approach import Path

SCHEMA = "neuropath.paths.v1"


def save_paths(file, case_name, paths, target, *, mode="A", reference="GT", target_group="TC",
               brain_mask_version="image_v1", extra=None):
    """paths: approach.Path 목록, target: 세계 좌표 목표점(mm)."""
    entries = []
    for p in paths:
        d = np.asarray(p.entry, float) - np.asarray(p.target, float)
        entries.append(dict(id=p.name, origin=p.origin,
                            entry_mm=[float(x) for x in p.entry], target_mm=[float(x) for x in p.target],
                            direction_from_target=[float(x) for x in d / np.linalg.norm(d)]))
    doc = dict(schema=SCHEMA, case=case_name, mode=mode, reference_mask=reference, target_group=target_group,
               target_mm=[float(x) for x in target], brain_mask_version=brain_mask_version, paths=entries)
    if extra:
        doc["extra"] = extra
    f = FsPath(file)
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(doc, ensure_ascii=False, indent=1))
    return f


def load_paths(file):
    """(문서 전체, Path 목록)을 돌려준다."""
    doc = json.loads(FsPath(file).read_text())
    if doc.get("schema") != SCHEMA:
        raise ValueError(f"지원하지 않는 형식이에요: {doc.get('schema')}")
    paths = [Path(e["id"], np.array(e["entry_mm"], float), np.array(e["target_mm"], float), e.get("origin", "loaded"))
             for e in doc["paths"]]
    return doc, paths
