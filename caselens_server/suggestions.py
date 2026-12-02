"""Suggested questions for the chat panel. Fixed wording chosen by simple rules from the case data (no LLM)."""
import re
CASE_RE = re.compile(r"^(ReMIND-\d{3})_(pre|intra)$")
def suggest(case_id: str, row) -> list:
    """Three items {kind, text}: case fact, general explanation, viewer control. row = clinical-table row or None."""
    m = CASE_RE.match(case_id or "")
    tp = m.group(2) if m else None
    row = row or {}
    yes = lambda k: str(row.get(k, "")).strip() == "Yes"
    hist = str(row.get("Histopathology") or "").strip().lower()
    if not row:
        fact = "이 증례에서 계산된 종양 부피는?"
    elif tp == "intra":
        fact = "수술 중 MRI에서 확인된 잔존 종양 정보는?"
    else:
        fact = "이 증례에서 확인된 진단 정보는?"
    if yes("1p/19q-codeleted"):
        general = "1p/19q 공동 결실은 무엇을 뜻하나요?"
    elif yes("IDH-mutant") or not row:
        general = "IDH 변이는 무엇을 뜻하나요?"
    elif "glioblastoma" in hist:
        general = "교모세포종은 어떤 종양인가요?"
    else:
        general = "WHO 등급은 어떻게 정해지나요?"
    if tp == "intra":
        control = "남은 종양을 보여 줘"
    elif yes("Enhancement"):
        control = "조영 증강 부위를 보여 줘"
    else:
        control = "종양을 위쪽에서 보여 줘"
    return [{"kind": "fact", "text": fact}, {"kind": "general", "text": general}, {"kind": "control", "text": control}]
