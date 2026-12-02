"""Converse tool-use loop (single agent, at most MAX_STEPS model calls) and the answer validator."""
from __future__ import annotations
import asyncio
import json
import re
from typing import Any
from . import config
from .prompts import HEADINGS, PLAIN_SYSTEM, RETRY_TEMPLATE, system_prompt
from .tools import TOOL_SPECS, Ctx, ToolError, execute_tool

CITE_RE = re.compile(r"\[([A-Za-z0-9_\-#.:]+)\s*\|\s*L([123])\]")
SECTION_KEYS = ("case_facts", "general", "not_available")
_HEAD_RES = [re.compile(r"^\s*#{1,3}\s*" + re.escape(h.lstrip("# ").split(" (")[0]) + r"\b.*$", re.M) for h in HEADINGS]
_SUBHEAD = re.compile(r"^\s*#{3,6}\s+\S")      # sub-headings (### 진단) group bullets
_SUBHEAD_MAX = 30
_SENT_PUNCT = re.compile(r"[.!?。;:,]|다\s*$|요\s*$")
def _is_subhead(line: str) -> bool:
    """A heading line is exempt from citations only when it is short and not a sentence, so facts cannot hide in it."""
    if not _SUBHEAD.match(line):
        return False
    body = line.strip().lstrip("#").strip()
    return len(body) < _SUBHEAD_MAX and not _SENT_PUNCT.search(body) and not CITE_RE.search(body)
# Only a real offer or question ending counts (드릴까요, 드릴게요, 드릴 수 있어요). A statement such as
# "화면에 보여 드릴 부위가 없습니다" is a fact and keeps its tag. Same rule as OFFER_RE in neuropath_web/answer_render.js.
_OFFER_LINE = re.compile(r"(화면|뷰어)[^.?!\n]*(드릴까요|드릴게요|드릴 ?수 있(어요|습니다)|보여 ?줄까요)\s*[?.!]*$")
_SENT_SPLIT = re.compile(r"(?<=[.!?。])\s+")
def _is_offer_sentence(sent: str) -> bool:
    return bool(_OFFER_LINE.search(CITE_RE.sub("", sent).strip()))
def is_offer_line(line: str) -> bool:
    """A short line that only offers to show something on screen. It states no case fact, so it needs no citation
    tag (and the renderer drops any tag it carries). Digits or a long line mean it is not just an offer."""
    body = CITE_RE.sub("", line).strip().lstrip("-*• ").strip()
    return 0 < len(body) <= 80 and not re.search(r"\d", body) and all(_is_offer_sentence(x) for x in _SENT_SPLIT.split(body))
_EMPTY = re.compile(r"^[\s\-*•>]*(해당\s*없음|없음)[\s.。]*$")

def split_sections(text: str) -> dict[str, str] | None:
    """Splits on the headings that are present. They may come in any order (the answer leads with the section that
    holds the direct answer); the dict keeps that order, and a missing section is ''. None when no heading is found."""
    pos = []
    for i, rx in enumerate(_HEAD_RES):
        m = rx.search(text)
        if m:
            pos.append((m.start(), m.end(), i))
    if not pos:
        return None
    pos.sort()
    out = {}
    for j, (_, end_of_head, i) in enumerate(pos):
        end = pos[j + 1][0] if j + 1 < len(pos) else len(text)
        out[SECTION_KEYS[i]] = text[end_of_head:end].strip()
    for k in SECTION_KEYS:
        out.setdefault(k, "")
    return out
def validate_answer(text: str, registry: dict, panels: dict | None = None, comparison: bool = False) -> list[str]:
    """`comparison` = two patients' cases are open: numeric sentences keep their own tag and the case headings /
    table columns are checked for another patient's L1 tags (`panels` maps left|right to the case shown).
    Format rules (sections may come in any order; the answer leads with the one holding the direct answer): at least one section heading (sections without content are left out), every content
    line of Case Facts and General Explanation carries a citation, and every cited id was returned by a tool in
    this turn with the same level."""
    errors = []
    secs = split_sections(text)
    if secs is None:
        return ["제목(사례 사실, 일반 설명, 확인 불가) 중 내용이 있는 것만 넣어야 합니다"]
    first = min(m.start() for m in (rx.search(text) for rx in _HEAD_RES) if m)
    if text[:first].strip():
        errors.append("첫 제목 앞에 다른 글이 있습니다 (제목으로 시작해야 합니다)")
    for key, body in secs.items():
        present = _HEAD_RES[SECTION_KEYS.index(key)].search(text) is not None
        if present and all(not l.strip() or _EMPTY.match(l) for l in body.splitlines()):
            errors.append(f"섹션 '{key}'가 비어 있습니다 (내용이 없는 섹션은 '해당 없음' 없이 제목째 빼세요)")
    for key in ("case_facts", "general"):
        for block in _blocks(secs[key]):
            errors.extend(_check_block(key, block, comparison))
    if comparison:
        errors.extend(case_attribution_errors(secs, registry, panels or {}))
    for sent in inference_in_l1(secs):
        errors.append(f"L1 태그가 붙은 문장에 추측·해석 표현이 있습니다 (사실만 쓰거나 L1 태그를 빼세요): {sent}")
    for cid, lvl in CITE_RE.findall(text):
        if cid not in registry:
            errors.append(f"이번 대화에서 검색되지 않은 인용: {cid}")
        elif registry[cid]["level"] != int(lvl):
            errors.append(f"인용 수준 불일치: {cid} | L{lvl} (실제 L{registry[cid]['level']})")
    return errors

_HEDGE_RE = re.compile(r"(거예요|거에요|거입니다|보일\b|보일 |수 있|것 같|듯합|듯해|아마)")
_OFFER_RE = re.compile(r"드릴|드려|보여 ?줄|제안")
_BULLET = re.compile(r"^\s*[-*•]\s+")
_TABLE = re.compile(r"^\s*\|.*\|\s*$")
_TABLE_SEP = re.compile(r"^[\s|:\-]+$")
_LEAD_TAGS = re.compile(r"^(?:\s*" + CITE_RE.pattern + r")+")
_END_TAG = re.compile(CITE_RE.pattern + r"[\s.!?。]*$")
# A number that states a value (volume, grade, coordinate, date). Names such as T1ce, T2, IDH1, 1p/19q, 3D are not numbers.
_NUMBER = re.compile(r"(?<![A-Za-z\d.\-_#])\d+(?:[.,]\d+)?(?:(?:mm|cm|mL|ml|mg|kg|Gy|cc)\b|(?![A-Za-z\d]))")
_LIST_NO = re.compile(r"^\s*\d+[.)]\s+")
def _sentences(line: str) -> list[str]:
    """Sentences of one line. A tag that follows the closing period belongs to the sentence before it."""
    out: list[str] = []
    for piece in _SENT_SPLIT.split(line.strip()):
        m = _LEAD_TAGS.match(piece)
        if m and out:
            out[-1] += " " + m.group(0).strip()
            piece = piece[m.end():].strip()
        if piece:
            out.append(piece)
    return out
def _blocks(body: str) -> list[tuple[str, list[str]]]:
    """Splits a section into citation blocks: a paragraph, a run of bullets or a table. Blank lines, sub-headings and
    offer lines end a block. A heading that is not a short sub-heading is a one-line block (facts cannot hide in it)."""
    blocks: list[tuple[str, list[str]]] = []
    cur: tuple[str, list[str]] | None = None
    def close():
        nonlocal cur
        if cur:
            blocks.append(cur)
        cur = None
    for line in body.splitlines():
        if not line.strip() or _EMPTY.match(line) or _is_subhead(line) or is_offer_line(line):
            close()
            continue
        if _SUBHEAD.match(line) or re.match(r"^\s*#{1,2}\s", line):
            close()
            blocks.append(("line", [line.strip().lstrip("#").strip()]))
            continue
        kind = "table" if _TABLE.match(line) else "bullets" if _BULLET.match(line) else "para"
        if cur is None or cur[0] != kind:
            close()
            cur = (kind, [])
        cur[1].append(line.strip())
    close()
    return blocks
def _check_block(key: str, block: tuple[str, list[str]], strict_numbers: bool = False) -> list[str]:
    """Block-level citation rules. Paragraphs and bullet runs need at least one tag and must end with one; in a
    two-case comparison (strict_numbers) a sentence with a number also needs a tag in the same sentence, otherwise the
    paragraph-end tag covers the numbers of its block; every table row is tagged; L1 is not mixed with L2/L3 in one block;
    and a block with any L1 tag states facts only (no hedge or prediction in any of its sentences)."""
    kind, lines = block
    errs: list[str] = []
    tag = lambda t: f"인용 태그 없는 줄({key}, {t}): "
    if kind == "table":
        rows = [l for l in lines if not _TABLE_SEP.match(l)]
        for i, row in enumerate(rows):
            if not CITE_RE.search(row) and not (i == 0 and len(rows) > 1 and not _NUMBER.search(row)):
                errs.append(tag("표 행") + row[:60])
    else:
        if not any(CITE_RE.search(l) for l in lines):
            errs.append(tag("문단") + lines[0][:60])
        else:
            last = lines[-1]
            sents = _sentences(last)
            while len(sents) > 1 and _is_offer_sentence(sents[-1]):
                sents[-1] = " ".join(m.group(0) for m in CITE_RE.finditer(sents[-1]))      # an offer sentence is not text, its tags stay
                if sents[-1]:
                    break
                sents.pop()
            if not _END_TAG.search(" ".join(sents)):
                errs.append(f"문단 끝에 인용 태그가 없습니다({key}): " + CITE_RE.sub("", last).strip()[-60:])
        for line in lines if strict_numbers else ():
            for sent in _sentences(line):
                plain = _LIST_NO.sub("", CITE_RE.sub("", sent)).strip()
                if _NUMBER.search(plain) and not CITE_RE.search(sent) and not _is_offer_sentence(plain):
                    errs.append(tag("숫자 문장") + plain[:60])
    levels = {lvl for l in lines for _, lvl in CITE_RE.findall(l)}
    if "1" in levels and levels & {"2", "3"}:
        errs.append(f"한 문단에 L1 근거와 L2/L3 근거가 섞여 있습니다({key}): " + CITE_RE.sub("", lines[0]).strip()[:60])
    return errs
_CASE_ID = re.compile(r"ReMIND-\d{3}")
_SIDE_WORDS = (("왼쪽", "left"), ("오른쪽", "right"))
_CELL_SPLIT = re.compile(r"\|(?![^\[\]]*\])")      # a cell separator; the pipe inside a tag [id | L1] is not one
_ANY_HEAD = re.compile(r"^\s*#{1,6}\s+(.*)$")
def _patients_named(text: str, panels: dict) -> set:
    """Patients a heading or a table header cell names: by case id, or by 왼쪽/오른쪽 through the open panels."""
    out = set(_CASE_ID.findall(text))
    for word, side in _SIDE_WORDS:
        m = _CASE_ID.match(panels.get(side) or "")
        if word in text and m:
            out.add(m.group(0))
    return out
def _foreign_l1(text: str, patient: str, registry: dict) -> list[str]:
    """Ids of L1 tags in `text` whose registered patient is somebody else."""
    return [cid for cid, lvl in CITE_RE.findall(text) if lvl == "1" and registry.get(cid, {}).get("case") not in (None, "", patient)]
def case_attribution_errors(secs: dict, registry: dict, panels: dict) -> list[str]:
    """Structure check for comparison answers. Under a sub-heading that names one case (or one side), and in a table
    column or row that names one case, no L1 tag may belong to another patient. A heading or cell that names no case, or
    both, is a comparison summary and may carry both patients' tags. Free sentences are not attributed by their words."""
    errs: list[str] = []
    for key in ("case_facts", "general"):
        cur, table = None, []
        def flush():
            nonlocal table
            rows = [r for r in table if not _TABLE_SEP.match(r)]
            table = []
            if not rows:
                return
            cells = lambda r: [c.strip() for c in _CELL_SPLIT.split(r.strip().strip("|"))]
            head = [_patients_named(c, panels) for c in cells(rows[0])]
            cols = {i: next(iter(h)) for i, h in enumerate(head) if len(h) == 1}
            for row in rows[1:] if len(rows) > 1 else []:
                cs = cells(row)
                if cols:
                    for i, c in enumerate(cs):
                        if i in cols:
                            for cid in _foreign_l1(c, cols[i], registry):
                                errs.append(f"표의 {cols[i]} 열에 다른 환자의 L1 근거가 있습니다: {cid}")
                    continue
                own = _patients_named(cs[0], panels) if cs else set()
                who = next(iter(own)) if len(own) == 1 else cur
                if who:
                    for cid in _foreign_l1(row, who, registry):
                        errs.append(f"표의 {who} 행에 다른 환자의 L1 근거가 있습니다: {cid}")
        for line in secs.get(key, "").splitlines():
            if _TABLE.match(line):
                table.append(line.strip())
                continue
            flush()
            m = _ANY_HEAD.match(line)
            if m:
                named = _patients_named(m.group(1), panels)
                cur = next(iter(named)) if len(named) == 1 else None
                continue
            if cur:
                for cid in _foreign_l1(line, cur, registry):
                    errs.append(f"{cur} 증례 소제목 아래에 다른 환자의 L1 근거가 있습니다: {cid}")
        flush()
    return errs
def inference_in_l1(secs: dict) -> list[str]:
    """Blocks that carry an L1 tag must state facts only. Flags hedged or predictive sentences
    (~ㄹ 거예요, ~수 있습니다, 보일, ~것 같다) anywhere in such a block. An offer to show something on screen is exempt."""
    bad = []
    for key in ("case_facts", "general"):
        for kind, lines in _blocks(secs.get(key, "")):
            if not any(lvl == "1" for l in lines for _, lvl in CITE_RE.findall(l)):
                continue
            for line in lines:
                for sent in _SENT_SPLIT.split(CITE_RE.sub("", line)):
                    if _HEDGE_RE.search(sent) and not _OFFER_RE.search(sent):
                        bad.append(sent.strip()[:60])
    return bad
def _text_of(msg: dict) -> str:
    return "".join(b.get("text", "") for b in msg.get("content", []) if "text" in b)

def _history_messages(history: list[dict]) -> list[dict]:
    msgs = []
    for h in history[-config.MAX_HISTORY_TURNS * 2:]:
        role, text = h["role"], h["text"][:config.MAX_MESSAGE_CHARS * 2]
        if msgs and msgs[-1]["role"] == role:
            continue
        if not msgs and role != "user":
            continue
        msgs.append({"role": role, "content": [{"text": text}]})
    if msgs and msgs[-1]["role"] == "user":
        msgs.pop()
    return msgs

async def _converse(client, **kw):
    return await asyncio.to_thread(client.converse, **kw)

def _short(obj: Any, n=300) -> str:
    s = json.dumps(obj, ensure_ascii=False, default=str)
    return s if len(s) <= n else s[:n] + "…"

async def run_plain(client, message: str, history: list[dict], model_id: str | None = None) -> dict:
    msgs = _history_messages(history) + [{"role": "user", "content": [{"text": message}]}]
    r = await _converse(client, modelId=model_id or config.MODEL_ID, system=[{"text": PLAIN_SYSTEM}], messages=msgs,
                        inferenceConfig={"maxTokens": config.MAX_TOKENS})
    return {"mode": "plain", "answer": _text_of(r["output"]["message"]), "sections": None, "citations": [], "tool_log": [],
            "validation": {"checked": False, "ok": None, "errors": []}, "steps": 1, "model_id": model_id or config.MODEL_ID}

async def run_agent(client, ctx: Ctx, message: str, history: list[dict], model_id: str | None = None) -> dict:
    model_id = model_id or config.MODEL_ID
    messages = _history_messages(history) + [{"role": "user", "content": [{"text": message}]}]
    system = [{"text": system_prompt(ctx.case_id, ctx.patient, ctx.panels, ctx.active)}]
    max_steps = config.MAX_STEPS_COMPARE if ctx.comparison else config.MAX_STEPS
    tool_log, steps, retried, final_text, errors = [], 0, False, "", []
    while True:
        if steps >= max_steps:
            errors = [f"도구 호출 단계 한도({max_steps})에 도달했습니다"]
            break
        steps += 1
        r = await _converse(client, modelId=model_id, system=system, messages=messages,
                            toolConfig={"tools": TOOL_SPECS}, inferenceConfig={"maxTokens": config.MAX_TOKENS})
        msg = r["output"]["message"]
        messages.append({"role": "assistant", "content": msg["content"]})
        uses = [b["toolUse"] for b in msg["content"] if "toolUse" in b]
        if uses:
            results = []
            for u in uses:
                entry = {"tool": u["name"], "input": u.get("input")}
                try:
                    res = await execute_tool(u["name"], u.get("input"), ctx)
                    entry.update(ok=True, summary=_short({k: v for k, v in res.items() if k not in ("documents", "state")}, 200))
                    if "documents" in res:
                        entry["documents"] = [d["citation"] for d in res["documents"]]
                    block = {"toolUseId": u["toolUseId"], "content": [{"text": json.dumps(res, ensure_ascii=False, default=str)}]}
                except ToolError as e:
                    entry.update(ok=False, error=str(e))
                    block = {"toolUseId": u["toolUseId"], "status": "error", "content": [{"text": json.dumps({"error": str(e)}, ensure_ascii=False)}]}
                tool_log.append(entry)
                results.append({"toolResult": block})
            messages.append({"role": "user", "content": results})
            continue
        final_text = _text_of(msg)
        errors = validate_answer(final_text, ctx.registry, ctx.panels, ctx.comparison)
        if errors and not retried:
            retried = True
            messages.append({"role": "user", "content": [{"text": RETRY_TEMPLATE.format(errors="; ".join(errors[:6]))}]})
            continue
        break
    cited = []
    for cid, lvl in dict.fromkeys(CITE_RE.findall(final_text)):
        info = ctx.registry.get(cid, {})
        cited.append({"id": cid, "level": int(lvl), "title": info.get("title"), "source_url": info.get("source_url"), "retrieved": cid in ctx.registry})
    return {"mode": "agent", "answer": final_text, "sections": split_sections(final_text),
            "citations": cited, "tool_log": tool_log,
            "validation": {"checked": True, "ok": not errors, "errors": errors, "retried": retried},
            "viewer_commands": ctx.viewer_commands, "dropped_chunks": ctx.dropped, "steps": steps, "model_id": model_id}
