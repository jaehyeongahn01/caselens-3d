"""Registered documents behind the evidence card. Only ids found in the index, the document registry or the case
list are served; no request value is ever used as a file path (paths come from the .meta.json sidecars)."""
import json
import re
from pathlib import Path
from caselens_rag import DOCS_DIR, SOURCES_MANIFEST
ID_RE = re.compile(r"^[A-Za-z0-9_\-]{1,64}(#[A-Za-z0-9]{1,8})?$")
CASE_RE = re.compile(r"^(ReMIND-\d{3})(_pre|_intra)?$")
L1_NOTE = "이 사실표는 TCIA ReMIND 임상 데이터 표의 값을 정해진 문장 틀에 넣어 만든 것입니다. 임상 기록이 아닙니다."
class Registry:
    def __init__(self, docs_dir: Path = DOCS_DIR, manifest: Path = SOURCES_MANIFEST):
        self.metas, self.chunks, self.manifest = {}, {}, {}
        for p in sorted(docs_dir.glob("level[123]/*.meta.json")):
            m = json.loads(p.read_text(encoding="utf-8"))
            self.metas[m["doc_id"]] = (p.parent / m["file"], m)
        cp = docs_dir / "index" / "chunks.jsonl"
        if cp.exists():
            for line in cp.read_text(encoding="utf-8").splitlines():
                if line.strip():
                    c = json.loads(line)
                    self.chunks[c["chunk_id"]] = c
        if manifest.exists():
            for s in json.loads(manifest.read_text(encoding="utf-8"))["documents"]:
                self.manifest[s["id"]] = s
    @staticmethod
    def _head(meta: dict) -> dict:
        return {"title": meta.get("title"), "level": meta.get("level"), "licence": meta.get("licence"),
                "source_url": meta.get("source_url"), "doi": meta.get("doi"), "retrieved_at": meta.get("retrieved_at")}
    @staticmethod
    def locate(text: str, chunk_text: str):
        """[start, end) of the chunk inside the stored document text, or None. A chunk is 'prefix + heading line + piece'."""
        lines = chunk_text.split("\n")
        for skip in (2, 1, 0):
            body = "\n".join(lines[skip:]).strip()
            if len(body) >= 20:
                i = text.find(body)
                if i >= 0:
                    return [i, i + len(body)]
        return None
    def get(self, cid: str, image_stats=None):
        """Returns the document dict, or None when the id is not registered."""
        if not ID_RE.match(cid):
            return None
        doc_id, _, _ = cid.partition("#")
        chunk = self.chunks.get(cid) if "#" in cid else None
        if "#" in cid and chunk is None:
            return None
        if doc_id in self.metas:
            path, meta = self.metas[doc_id]
            text = path.read_text(encoding="utf-8")
            out = {"id": cid, "doc_id": doc_id, "kind": "fact_sheet" if meta["level"] == 1 else "full_text",
                   **self._head(meta), "quote_only": False, "text": text, "highlight": None, "chunk_text": None}
            if meta["level"] == 1:
                out["note"] = L1_NOTE
            if chunk:
                out["chunk_text"] = chunk["text"]
                out["highlight"] = self.locate(text, chunk["text"])
            return out
        s = self.manifest.get(doc_id)
        if s is not None:
            quote = chunk["text"] if chunk and s["policy"] == "quote_only" else None
            return {"id": cid, "doc_id": doc_id, "kind": "quote_only" if s["policy"] == "quote_only" else "metadata",
                    **self._head(s), "quote_only": s["policy"] == "quote_only", "text": None, "highlight": None, "chunk_text": quote,
                    "note": "저작권 때문에 원문을 저장하지 않았어요. 제목, 라이선스, 원문 링크만 보여 드려요." if s["policy"] == "quote_only" else None}
        m = re.match(r"^(IMG|SEG)-(.+)$", cid)
        cm = CASE_RE.match(m.group(2)) if m else None
        if cm and any(cm.group(1) in meta.get('case_ids', []) for _, meta in self.metas.values()):
            return self._case_doc(cid, m.group(1), m.group(2), image_stats)
        if cid == "VIEWER-STATE":
            return {"id": cid, "kind": "viewer_state", "title": "뷰어 상태 (코드가 보고한 값)", "level": 1, "licence": None, "source_url": None,
                    "doi": None, "retrieved_at": None, "quote_only": False, "highlight": None, "chunk_text": None,
                    "text": "3D 뷰어가 명령을 실행한 뒤 스스로 보고한 상태(증례, 보이는 구조, 카메라 위치 등)입니다. 문서가 아니라 화면의 현재 값이에요.",
                    "note": None}
        return None
    def _case_doc(self, cid, kind, case, image_stats):
        if kind == "SEG":
            text = ("이 증례의 분할 라벨 번호와 이름은 뷰어 내보내기 파일(seg_labels.json)에서 읽었고, 각 라벨의 의미는 "
                    "ReMIND 논문 요약(Level 2, remind-segmentation-definitions-ko)에서 가져왔어요.")
            title = f"분할 라벨 정보 ({case})"
            src = None
        else:
            title = f"영상 분할 통계 ({case})"
            src = None
            text = ("영상 코드가 이 증례의 NIfTI 분할 마스크에서 계산한 값입니다. 각 라벨의 복셀 수에 복셀 부피를 곱해 부피(mL)를 구하고, "
                    "마스크의 무게중심(centroid)과 경계 상자(bbox) 크기를 mm 단위로 계산해요. 언어 모델이 만든 값이 아니에요.")
            if image_stats:
                text += "\n\n" + image_stats
        return {"id": cid, "kind": "image_stats" if kind == "IMG" else "seg_info", "title": title, "level": 1, "licence": "CC BY 4.0 (ReMIND 영상 데이터에서 계산)",
                "source_url": "https://www.cancerimagingarchive.net/collection/remind/", "doi": "10.7937/3RAG-D070", "retrieved_at": None,
                "quote_only": False, "text": text, "highlight": None, "chunk_text": None, "note": None}
def format_stats(res: dict) -> str:
    lines = []
    for e in res.get("entries", []):
        lines.append(f"[{e['case_id']}] 격자 간격 {e.get('grid_spacing_mm')} mm")
        for k, v in e.get("labels", {}).items():
            vol = v.get("volume_ml")
            lines.append(f"- {v.get('name', k)}: 부피 {vol} mL" if vol is not None else f"- {v.get('name', k)}")
    return "\n".join(lines)
