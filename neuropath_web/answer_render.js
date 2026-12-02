/* CaseLens answer renderer: turns the agent's raw answer (sections in any order, citation tags like [L1-ReMIND-013#01 | L1])
   into DOM nodes. Agent text reaches the DOM through textContent / createTextNode only, never innerHTML.
   Exposes window.CLRender (also usable from tests). */
(function (root) {
'use strict';
const CITE_RE = /\[([A-Za-z0-9_\-#.:]+)\s*\|\s*L([123])\]/g;      // same shape as CITE_RE in caselens_agent/agent.py
const EMPTY_RE = /^[\s\-*•>]*(해당\s*없음|없음)[\s.。]*$/;
const SECTIONS = [
  { key: 'case_facts', title: '사례 사실', sub: 'Case Facts', cls: 'sec-facts' },
  { key: 'general', title: '일반 설명', sub: 'General Explanation', cls: 'sec-general' },
  { key: 'not_available', title: '확인 불가', sub: 'Not Available', cls: 'sec-na' },
];
const SUP = { 0: '⁰', 1: '¹', 2: '²', 3: '³', 4: '⁴', 5: '⁵', 6: '⁶', 7: '⁷', 8: '⁸', 9: '⁹' };
const sup = (n) => String(n).replace(/\d/g, (d) => SUP[d]);
const badge = (n) => String(n);      // plain number inside the round marker (the CSS draws the circle)
const NUM_RE = /(?<![A-Za-z\d.\-_#])\d+(?:[.,]\d+)?(?:(?:mm|cm|mL|ml|mg|kg|Gy|cc)\b|(?![A-Za-z\d]))/;      // a value, not a name like T1ce / 1p/19q; same as _NUMBER in agent.py
function el(doc, tag, cls, text) {
  const e = doc.createElement(tag);
  if (cls) e.className = cls;
  if (text !== undefined) e.textContent = text;
  return e;
}
const docKey = (id) => String(id).split('#')[0];

/* Collects the cited documents in order of first appearance. Chunks of the same document share one entry.
   `citations` (data.citations) supplies titles and urls; entries listed there but not tagged in the text come last. */
function collectSources(texts, citations) {
  const byKey = new Map(), list = [];
  const info = new Map();
  for (const c of citations || []) if (c && typeof c.id === 'string') info.set(c.id, c);
  const add = (id, level) => {
    const key = docKey(id);
    let d = byKey.get(key);
    if (!d) {
      d = { n: list.length + 1, key, chunks: [], level: Number(level) || 0, title: null, source_url: null, retrieved: false, known: false };
      byKey.set(key, d); list.push(d);
    }
    if (!d.chunks.includes(id)) d.chunks.push(id);
    const c = info.get(id);
    if (c) {
      d.known = true; d.level = Number(c.level) || d.level;
      if (!d.title && c.title) d.title = String(c.title);
      if (!d.source_url && c.source_url) d.source_url = String(c.source_url);
      d.retrieved = d.retrieved || !!c.retrieved;
    }
    return d;
  };
  for (const t of texts) for (const m of String(t || '').matchAll(CITE_RE)) add(m[1], m[2]);
  for (const c of info.values()) add(c.id, c.level);
  return list;
}
const sourceOf = (sources, id) => sources.find((s) => s.key === docKey(id));

/* Inline: **bold** and citation tags. Each tag becomes a small round button holding the source number (one number per
   document); its tooltip names the source number and chunk id and a click opens that chunk. A marker for a chunk that
   already has one in the same block (ctx.seen, one set per block) is left out, except in a sentence that holds a number. */
function renderInline(doc, parent, text, ctx) {
  const full = String(text);
  let off = 0;
  for (const p of full.split(/(\*\*[^*\n]+\*\*)/)) {
    if (/^\*\*[^*\n]+\*\*$/.test(p)) { const b = el(doc, 'strong'); inlineCites(doc, b, p.slice(2, -2), ctx, full, off + 2); parent.appendChild(b); }
    else inlineCites(doc, parent, p, ctx, full, off);
    off += p.length;
  }
}
function inlineCites(doc, parent, text, ctx, full, off) {
  let last = 0, buf = '';
  const flush = () => { if (buf) { parent.appendChild(doc.createTextNode(buf)); buf = ''; } };
  const seen = ctx && ctx.seen;
  for (const m of text.matchAll(CITE_RE)) {
    buf += text.slice(last, m.index);
    last = m.index + m[0].length;
    const s = ctx && ctx.sources ? sourceOf(ctx.sources, m[1]) : null;
    const n = s ? s.n : null;
    if (seen) {
      const before = full.slice(0, off + m.index).replace(/[\s.!?。]+$/, '');      // the sentence this tag closes
      const start = Math.max(before.lastIndexOf('. '), before.lastIndexOf('? '), before.lastIndexOf('! '), before.lastIndexOf('。')) + 1;
      if (seen.has(m[1]) && !NUM_RE.test(stripCites(before.slice(start)))) { buf = buf.replace(/[ \t]+$/, ' '); continue; }
      seen.add(m[1]);
    }
    buf = buf.replace(/[ \t]+$/, ''); flush();
    const known = !!(s && s.known);
    const b = el(doc, 'button', 'cite ' + (m[2] === '1' ? 'case' : 'lit') + (known ? '' : ' unk'), n === null ? '?' : badge(n));
    b.type = 'button';
    b.dataset.n = n === null ? '' : String(n);
    b.dataset.cid = m[1];
    if (known) { b.title = '출처 ' + n + ' · ' + m[1]; b.setAttribute('aria-label', '출처 ' + n + ' 원문 열기 (' + m[1] + ')'); b.onclick = () => ctx.onCite && ctx.onCite({ id: m[1], level: Number(m[2]), title: s.title, source_url: s.source_url, retrieved: s.retrieved }); }
    else { b.title = '알 수 없는 출처'; b.disabled = true; }
    parent.appendChild(b);
  }
  buf += text.slice(last);
  flush();
}
/* Blocks: headings (#..####), bullet lists, short tables (| a | b |), paragraphs. */
function renderBlocks(doc, parent, text, ctx) {
  const lines = String(text || '').replace(/\r/g, '').split('\n');
  let ul = null, table = null, para = null;
  const closeAll = () => { ul = null; table = null; para = null; };
  const fresh = (c) => Object.assign({}, c, { seen: new Set() });      // marker dedupe is per block (paragraph, bullet run, table)
  const hctx = fresh;
  let bctx = ctx;
  for (const raw of lines) {
    const line = raw.replace(/\s+$/, '');
    if (!line.trim()) { closeAll(); continue; }
    let m;
    if ((m = /^\s*#{1,6}\s+(.*)$/.exec(line))) {
      closeAll(); const h = el(doc, 'div', 'h'); renderInline(doc, h, m[1], hctx(ctx)); parent.appendChild(h);
    } else if ((m = /^\s*[-*•]\s+(.*)$/.exec(line))) {
      table = null; para = null;
      if (!ul) { ul = el(doc, 'ul'); parent.appendChild(ul); bctx = fresh(ctx); }
      const li = el(doc, 'li'); renderInline(doc, li, m[1], bctx); ul.appendChild(li);
    } else if (/^\s*\|.*\|\s*$/.test(line)) {
      ul = null; para = null;
      const cells = line.trim().replace(/^\||\|$/g, '').split(/\|(?![^\[]*\])/).map((c) => c.trim());   // a '|' inside [id | L1] is not a cell border
      if (cells.every((c) => /^:?-{2,}:?$/.test(c))) continue;              // separator row
      if (!table) { const wrap = el(doc, 'div', 'tw'); table = el(doc, 'table'); wrap.appendChild(table); parent.appendChild(wrap); table.dataset.rows = '0'; bctx = fresh(ctx); }
      const head = table.dataset.rows === '0';
      const tr = el(doc, 'tr');
      for (const c of cells) { const td = el(doc, head ? 'th' : 'td'); renderInline(doc, td, c, fresh(ctx)); tr.appendChild(td); }
      table.appendChild(tr); table.dataset.rows = String(Number(table.dataset.rows) + 1);
    } else {
      ul = null; table = null;
      if (!para) { para = el(doc, 'p'); parent.appendChild(para); bctx = fresh(ctx); } else para.appendChild(doc.createTextNode(' '));
      renderInline(doc, para, line.trim(), bctx);
    }
  }
}

/* An offer to show something on screen states no fact, so it never carries a citation marker.
   Same rule as is_offer_line in caselens_agent/agent.py. */
const OFFER_RE = /(화면|뷰어)[^.?!\n]*(드릴까요|드릴게요|드릴 ?수 있(어요|습니다)|보여 ?줄까요)\s*[?.!]*$/;
const stripCites = (t) => String(t).replace(CITE_RE, '');
const isOfferText = (t) => { const b = stripCites(t).trim().replace(/^[-*•\s]+/, '').trim(); return b.length > 0 && b.length <= 80 && !/\d/.test(b) && b.split(/(?<=[.!?。])\s+/).every((x) => OFFER_RE.test(x.trim())); };
/* Offer lines lose their tags and become a muted last line; a fact sentence followed by an offer keeps the tags on the fact part. */
function prepareText(text) {
  const out = [], offers = [];
  for (const raw of String(text || '').replace(/\r/g, '').split('\n')) {
    if (isOfferText(raw)) { offers.push(stripCites(raw).trim().replace(/^[-*•]\s+/, '')); continue; }
    const tags = raw.match(CITE_RE);
    const sents = stripCites(raw).trim().split(/(?<=[.!?。])\s+/);
    let i = sents.length;
    while (i > 1 && isOfferText(sents[i - 1])) i--;
    if (tags && i < sents.length) { out.push(sents.slice(0, i).join(' ') + ' ' + tags.join(' ')); offers.push(sents.slice(i).join(' ')); }
    else out.push(raw);
  }
  return { text: out.join('\n'), offers };
}
/* Whole answer as one continuous flow: no section headers, boxes or collapsing. The raw sections are kept only to
   decide what is shown (empty ones are hidden) and in which order (the answer leads with the direct answer).
   The case-linked part gets a small label and a light left border when it follows a general explanation;
   Not Available is a plain sentence. Falls back to plain blocks without sections. */
function renderAnswer(doc, parent, data, onCite) {
  const sections = data && data.sections && typeof data.sections === 'object' ? data.sections : null;
  const ordered = sections ? Object.keys(sections).map((k) => SECTIONS.find((s) => s.key === k)).filter(Boolean) : [];   // keeps the order the answer used
  const shown = ordered.filter((s) => { const t = String(sections[s.key] || ''); return t.trim() && !t.split('\n').every((l) => !l.trim() || EMPTY_RE.test(l)); });
  const prepared = shown.map((s) => prepareText(sections[s.key]));
  const texts = sections ? prepared.map((p) => p.text) : [String((data && data.answer) || '')];   // source numbers follow display order
  const sources = collectSources(texts, data && data.citations);
  const ctx = { sources, onCite };
  const flow = el(doc, 'div', 'flow');
  if (sections) {
    const offers = [];
    shown.forEach((s, i) => {
      const part = el(doc, 'div', 'sb part ' + s.cls); part.dataset.key = s.key;
      if (s.key === 'case_facts' && i > 0 && shown[0].key !== 'not_available') { part.classList.add('linked'); part.appendChild(el(doc, 'div', 'caselabel', '이 증례에서는')); }
      renderBlocks(doc, part, prepared[i].text, ctx);
      offers.push(...prepared[i].offers);
      if (part.childNodes.length) flow.appendChild(part);
    });
    if (offers.length) { const o = el(doc, 'p', 'offer'); renderInline(doc, o, offers.join(' '), { sources: [] }); flow.appendChild(o); }
  } else {
    const body = el(doc, 'div', 'sb plain'); renderBlocks(doc, body, texts[0], ctx); flow.appendChild(body);
  }
  parent.appendChild(flow);
  return sources;
}
root.CLRender = { CITE_RE, SECTIONS, docKey, collectSources, renderInline, renderBlocks, renderAnswer, sup, badge };
})(typeof window !== 'undefined' ? window : globalThis);
