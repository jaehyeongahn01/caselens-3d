/* CaseLens AI Copilot panel (right column of index.html). Active only when the backend answers
   (same origin, X-CaseLens-Backend header); otherwise the input stays disabled with a short explanation.
   All text from the agent or the backend reaches the DOM through textContent only (never innerHTML).
   The only innerHTML below is for the fixed SVG icons defined in this file. */
(function () {
'use strict';
const ICON = {
  spark: '<svg class="ico" viewBox="0 0 24 24" fill="currentColor" stroke="none"><path d="M12 2c.6 4.8 2.7 8.2 8 10-5.3 1.8-7.4 5.2-8 10-.6-4.8-2.7-8.2-8-10 5.3-1.8 7.4-5.2 8-10z"/></svg>',
  user: '<svg class="ico" viewBox="0 0 24 24"><circle cx="12" cy="8.5" r="3.6"/><path d="M5 20c.8-3.7 3.7-5.5 7-5.5s6.2 1.8 7 5.5"/></svg>',
  db: '<svg class="ico" viewBox="0 0 24 24"><ellipse cx="12" cy="6" rx="8" ry="3"/><path d="M4 6v6c0 1.7 3.6 3 8 3s8-1.3 8-3V6M4 12v6c0 1.7 3.6 3 8 3s8-1.3 8-3v-6"/></svg>',
  up: '<svg class="ico" viewBox="0 0 24 24"><path d="M7 11v9H4v-9zM7 11l4-8c1.7 0 2.5 1.3 2.2 3L12.7 9H19a2 2 0 0 1 2 2.4l-1.3 6.5A2 2 0 0 1 17.8 19H7"/></svg>',
  tap: '<svg class="ico" viewBox="0 0 24 24"><path d="M9 11V5a2 2 0 0 1 4 0v5l5 1.5a2 2 0 0 1 1.4 2.3L18.5 19a2 2 0 0 1-2 1.5H11a2 2 0 0 1-1.6-.8L5 14l1.2-1.2a1.5 1.5 0 0 1 1.9-.2L9 13"/></svg>',
  down: '<svg class="ico" viewBox="0 0 24 24"><path d="M7 13V4H4v9zM7 13l4 8c1.7 0 2.5-1.3 2.2-3L12.7 15H19a2 2 0 0 0 2-2.4l-1.3-6.5A2 2 0 0 0 17.8 5H7"/></svg>',
};
const $ = (id) => document.getElementById(id);
const log = $('clChatLog'), input = $('clChatInput'), send = $('clChatSend'), reset = $('clReset');
if (!log || !input || !send || !window.CLRender) return;
let history = [];
let online = false;
let suggestions = [], sugCase = null, started = false;
const CMD_LABEL = { focus_tumor: '종양 보기', set_camera_view: '카메라 이동', set_modality: '영상 종류 변경', set_slice_position: '단면 이동',
  highlight_segmentation: '종양 강조', set_brain_opacity: '뇌 투명도 조절', show_structure: '구조 표시', hide_structure: '구조 숨김', reset_view: '시점 초기화' };
const STEP_MS = 1000;
let playing = null;    // { stop() } of the running replay (one at a time)

function el(tag, cls, text) {
  const e = document.createElement(tag);
  if (cls) e.className = cls;
  if (text !== undefined) e.textContent = text;
  return e;
}
function icon(name, cls) { const s = el('span', cls); s.innerHTML = ICON[name]; return s; }   // fixed constants only
function scrollDown() { log.scrollTop = log.scrollHeight; }
function botBubble(text, extraCls) {
  const row = el('div', 'msg bot'), b = el('div', 'bubble' + (extraCls ? ' ' + extraCls : ''));
  if (text) b.textContent = text;
  row.append(icon('spark', 'av'), b);
  log.appendChild(row); scrollDown();
  return b;
}
function userBubble(text) {
  const row = el('div', 'msg user');
  row.append(el('div', 'bubble', text), icon('user', 'av'));
  log.appendChild(row); scrollDown();
}
function currentCase() { try { const st = window.CaseLens.getState(); return st.case ? st.case.id : null; } catch (e) { return null; } }   // the active panel's case
const SIDE_KO = { left: '왼쪽', right: '오른쪽' };
// Which panels are open: [['left', caseId], ['right', caseId]] (from the schema-2 state; an older state is one left panel)
function openPanels() {
  try {
    const st = window.CaseLens.getState();
    if (st.viewers) return ['left', 'right'].filter((k) => st.viewers[k] && st.viewers[k].case).map((k) => [k, st.viewers[k].case.id]);
    return st.case ? [['left', st.case.id]] : [];
  } catch (e) { return []; }
}
// Two panels showing two different patients: a fixed comparison chip (no LLM call) is offered.
const COMPARE_CHIP = { kind: 'compare', text: '두 증례의 진단을 비교해 주세요' };
function casePatient(id) { return String(id).replace(/_(pre|intra)$/, ''); }
function comparing() { const p = openPanels(); return p.length === 2 && casePatient(p[0][1]) !== casePatient(p[1][1]); }
function activeSide() { try { const a = window.CaseLens.getState().active; return a === 'right' ? 'right' : 'left'; } catch (e) { return 'left'; } }
// The line above the input tells which panel the AI works on when the user names none.
function updateTarget() {
  const t = $('clTarget'); if (!t) return;
  const id = currentCase();
  const txt = id ? 'AI 대상: ' + SIDE_KO[activeSide()] + ' · ' + id : 'AI 대상: 없음';
  if (t.textContent !== txt) t.textContent = txt;
}
function sugButton(item, big) {
  const b = el('button', (big ? 'sug' : 'chip') + (item.kind === 'control' ? ' ctl' : ''));
  b.type = 'button';
  if (item.kind === 'control') b.appendChild(icon('tap', 'sico'));
  b.appendChild(el('span', 'sq', item.text));
  if (item.kind === 'control') b.appendChild(el('span', 'tag', '화면 조작'));
  b.onclick = () => ask(item.text);
  return b;
}
function renderSuggestions() {
  const chips = $('clSugChips');
  if (chips) { chips.replaceChildren(); chips.hidden = !(started && suggestions.length); }
  const old = log.querySelector('.sugs'); if (old) old.remove();
  if (!online || !suggestions.length) return;
  if (started) { for (const it of suggestions) chips.appendChild(sugButton(it, false)); chips.hidden = false; return; }
  const box = el('div', 'sugs');
  for (const it of suggestions) box.appendChild(sugButton(it, true));
  log.appendChild(box); scrollDown();
}
async function loadSuggestions() {
  updateTarget();
  const id = currentCase();
  const key = id ? id + (comparing() ? '|' + openPanels().map((p) => p[1]).join('|') : '') : null;
  if (!online || !id || key === sugCase) return;
  sugCase = key;
  try {
    const r = await fetch('/api/suggestions/' + encodeURIComponent(id));
    if (!r.ok) throw new Error('HTTP ' + r.status);
    const j = await r.json();
    if (sugCase !== key) return;
    suggestions = Array.isArray(j.items) ? j.items.filter((x) => x && typeof x.text === 'string').slice(0, 3) : [];
  } catch (e) { suggestions = []; }
  if (sugCase === key && comparing()) suggestions = suggestions.concat([COMPARE_CHIP]);
  renderSuggestions();
}
function welcome() {
  updateTarget();
  botBubble(online ? '이 증례에 대해 질문하거나 뷰어 조작을 요청해 보세요.'
    : 'AI Copilot은 백엔드가 실행 중일 때만 사용할 수 있어요. 터미널에서 python -m caselens_server 를 실행하고 http://127.0.0.1:8000 으로 접속하세요.');
  renderSuggestions();
}

function caseThumb() {
  // 답변 시점의 현재 증례 축상(axial) 단면을 작은 캔버스로 복사한다
  const src = $('cAx'), c = document.createElement('canvas');
  c.width = c.height = 192;
  const x = c.getContext('2d'); x.fillStyle = '#000'; x.fillRect(0, 0, 192, 192);
  if (src && src.width && src.height) {
    const s = Math.min(192 / src.width, 192 / src.height), w = src.width * s, h = src.height * s;
    x.drawImage(src, (192 - w) / 2, (192 - h) / 2, w, h);
  }
  return c;
}

let lastSources = [];
function renderAnswer(bubble, data) {
  lastSources = window.CLRender.renderAnswer(document, bubble, data, (c) => openDoc(c));
  // Tool log and format-check failures are debug output: shown only when localStorage cl.debug === '1'. The API keeps tool_log and validation.
  let debug = false;
  try { debug = localStorage.getItem('cl.debug') === '1'; } catch (e) { /* storage blocked: stay hidden */ }
  if (!debug) return;
  const v = data.validation || {};
  if (v.checked && !v.ok) bubble.appendChild(el('div', 'bad', '형식 검사 실패: ' + (v.errors || []).join(' / ')));
  if (data.tool_log && data.tool_log.length) {
    const d = el('details'); d.appendChild(el('summary', '', '도구 호출 (' + data.tool_log.length + ')'));
    for (const t of data.tool_log) d.appendChild(el('div', '', `${t.ok ? '✓' : '✗'} ${t.tool} ${JSON.stringify(t.input)}${t.error ? ' → ' + t.error : ''}`));
    bubble.appendChild(d);
  }
}
function renderEvidence(data) {
  const srcs = lastSources;
  if (!srcs.length) return;
  const card = el('div', 'evid'), t = el('div', 't');
  const h = el('h4'); h.append(icon('db'), document.createTextNode('근거'));
  t.appendChild(h);
  const ul = el('ol');
  for (const s of srcs) {
    const li = el('li');
    li.appendChild(el('span', 'no', window.CLRender.badge(s.n)));
    li.appendChild(el('span', 'lv', 'L' + s.level));
    const open = el('button', 'src', String(s.title || s.key));
    open.type = 'button'; open.title = '원문 열기';
    open.onclick = () => openDoc({ id: s.chunks[0], level: s.level, title: s.title, source_url: s.source_url, retrieved: s.retrieved });
    li.appendChild(open);
    if (!s.retrieved) li.appendChild(el('span', 'lv na', '검색되지 않음'));
    const idl = el('div', 'id', '[' + s.chunks.join(', ') + ' | L' + s.level + ']');
    if (s.source_url) idl.title = String(s.source_url);
    li.appendChild(idl);
    ul.appendChild(li);
  }
  t.appendChild(ul);
  const lg = el('div', 'legend');
  const lc = el('span'), ll = el('span');
  lc.append(el('i', 'c', '1'), document.createTextNode('증례 데이터')); ll.append(el('i', 'l', '2'), document.createTextNode('문헌'));
  lg.append(lc, ll); t.appendChild(lg);
  const th = el('div', 'th');
  th.appendChild(caseThumb());
  let cap = '현재 증례의 축상 단면';
  try { const st = window.CaseLens.getState(); if (st.case) cap = st.case.id + (st.modality ? ' · ' + st.modality : ''); } catch (e) { /* keep default */ }
  th.appendChild(el('div', '', cap));
  card.append(t, th);
  log.appendChild(card);
}

// ---- 설명 다시 보기: 기록된 viewer_commands를 같은 허용 목록 검사(window.CaseLens.execute)로 다시 실행한다. LLM 호출 없음.
function renderReplay(data, caseId) {
  const cmds = Array.isArray(data.viewer_commands) ? data.viewer_commands.filter((c) => c && typeof c.name === 'string') : [];
  if (!cmds.length) return;
  const box = el('div', 'replay'), row = el('div', 'rrow');
  const go = el('button', 'rbtn', '▶ 설명 다시 보기'), stop = el('button', 'rbtn stop', '■ 정지'), step = el('span', 'rstep');
  go.type = stop.type = 'button'; stop.hidden = true;
  const notice = el('div', 'rnote'); notice.hidden = true;
  row.append(go, stop, step); box.append(row, notice);
  log.appendChild(box);
  // Which panel a recorded command runs on: the panel showing its case wins over the recorded side (the layout may have been swapped).
  function targetOf(c, open) {
    if (!c.case_id) return { side: c.viewer === 'left' || c.viewer === 'right' ? c.viewer : null, ok: true };
    const hits = open.filter((p) => p[1] === c.case_id).map((p) => p[0]);
    if (!hits.length) return { side: null, ok: false };
    return { side: hits.length === 1 ? hits[0] : (hits.includes(c.viewer) ? c.viewer : hits[0]), ok: true };
  }
  go.onclick = async () => {
    notice.hidden = true; notice.replaceChildren();
    const now = currentCase(), open = openPanels();
    const missing = cmds.map((c) => c.case_id).find((id, i) => id && !targetOf(cmds[i], open).ok);
    const legacy = !cmds.some((c) => c.case_id);     // answers recorded before panels existed: compare with the case asked about
    const want = missing || (legacy && caseId && now !== caseId ? caseId : null);
    if (want) {
      notice.appendChild(document.createTextNode('이 답변은 ' + want + ' 증례에서 만든 것이라 지금 열려 있는 증례(' + (open.map((p) => p[1]).join(', ') || '없음') + ')에서는 다시 볼 수 없어요. '));
      const back = el('button', 'rbtn', want + (missing ? ' 열기' : '(으)로 돌아가기')); back.type = 'button';
      back.onclick = async () => {
        back.disabled = true;
        const r = await window.CaseLens.execute({ id: 'replay-back', name: 'load_case', args: { case_id: want } });
        if (r.ok) { notice.hidden = true; notice.replaceChildren(); } else { back.disabled = false; step.textContent = '증례를 바꾸지 못했어요'; }
      };
      notice.appendChild(back); notice.hidden = false; return;
    }
    if (playing) playing.stop();
    let cancelled = false, timer = null, wake = null;
    const me = { stop() { cancelled = true; clearTimeout(timer); if (wake) wake(); } };
    playing = me; go.disabled = true; stop.hidden = false;
    stop.onclick = () => me.stop();
    let msg = '';
    for (let i = 0; i < cmds.length && !cancelled; i++) {
      const c = cmds[i];
      step.textContent = (i + 1) + '/' + cmds.length + ' ' + (CMD_LABEL[c.name] || c.name);
      const cmd = { id: 'replay-' + (i + 1), name: c.name, args: c.args || {} };
      const t = targetOf(c, openPanels());
      if (t.side) { cmd.viewer = t.side; if (c.case_id) cmd.case_id = c.case_id; }
      const r = await window.CaseLens.execute(cmd);
      if (!r.ok) { msg = (i + 1) + '/' + cmds.length + ' 단계를 실행하지 못했어요 (' + ((r.error && r.error.code) || 'error') + ')'; break; }
      if (i < cmds.length - 1 && !cancelled) await new Promise((res) => { wake = res; timer = setTimeout(res, STEP_MS); });
    }
    if (!msg) msg = cancelled ? '중지했어요' : '재생이 끝났어요 (' + cmds.length + '단계)';
    step.textContent = msg; stop.hidden = true; go.disabled = false;
    if (playing === me) playing = null;
  };
}
function renderFeedback(question, answer, caseId) {
  const box = el('div', 'fb'), up = el('button'), down = el('button'), msg = el('span');
  up.appendChild(icon('up')); down.appendChild(icon('down'));
  up.title = '도움이 됐어요'; down.title = '도움이 안 됐어요';
  up.setAttribute('aria-label', '좋아요'); down.setAttribute('aria-label', '아쉬워요');
  async function rate(rating, btn) {
    up.disabled = down.disabled = true;
    try {
      const r = await fetch('/api/feedback', { method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ rating, question, answer: answer.slice(0, 12000), case_id: caseId }) });
      if (!r.ok) throw new Error('HTTP ' + r.status);
      btn.classList.add('on'); msg.textContent = '이 컴퓨터에 기록했어요';
    } catch (e) { up.disabled = down.disabled = false; msg.textContent = '기록하지 못했어요: ' + e.message; }
  }
  up.onclick = () => rate('up', up); down.onclick = () => rate('down', down);
  box.append(up, down, msg);
  log.appendChild(box);
}

function ask(text) { if (send.disabled) return; input.value = text; submit(); }
async function submit() {
  const text = input.value.trim();
  if (!text || send.disabled) return;
  input.value = ''; send.disabled = true;
  const asked = currentCase();
  if (!started) { started = true; renderSuggestions(); }
  userBubble(text);
  const wait = botBubble('답변 생성 중…', 'pending');
  try {
    const hdrs = Object.assign({ 'Content-Type': 'application/json' }, window.CaseLensBridge && window.CaseLensBridge.headers ? window.CaseLensBridge.headers() : {});
    const body = { message: text, mode: 'agent', history: history.slice(-12) };
    if (asked) {      // 뷰어 연결 전에도 서버가 증례를 알 수 있게: 활성 패널 증례, 패널별 증례, 활성 패널
      body.case_id = asked;
      body.viewers = openPanels().map((p) => ({ id: p[0], case_id: p[1] }));
      body.active = activeSide();
    }
    const r = await fetch('/api/agent/chat', { method: 'POST', headers: hdrs, body: JSON.stringify(body) });
    if (!r.ok) {
      let detail = '';
      if (r.status === 429) { try { detail = (await r.json()).detail || ''; } catch (e) { /* no body */ } }   // daily cap: a clear Korean message
      throw new Error(detail || 'HTTP ' + r.status);
    }
    const data = await r.json();
    wait.classList.remove('pending'); wait.textContent = '';
    const top = wait.parentElement;
    renderAnswer(wait, data);
    renderEvidence(data);
    renderReplay(data, asked);
    const answer = String(data.answer || '');
    let caseId = null;
    try { const st = window.CaseLens.getState(); caseId = st.case ? st.case.id : null; } catch (e) { /* no case */ }
    renderFeedback(text, answer, caseId);
    // short answers: show everything down to the feedback buttons; long ones: start of the answer (the evidence card follows below, scroll to reach it)
    const startY = top.offsetTop - log.offsetTop;
    if (log.scrollHeight - startY <= log.clientHeight) scrollDown();
    else log.scrollTop = Math.max(0, startY - 8);
    history.push({ role: 'user', text }, { role: 'assistant', text: answer.slice(0, 3900) });
  } catch (e) {
    wait.textContent = '오류: ' + e.message; scrollDown();
  } finally { send.disabled = false; input.focus(); }
}

function activate() {
  online = true; input.disabled = false; send.disabled = false; input.placeholder = '질문을 입력하세요...';
  send.onclick = submit;
  loadSuggestions(); setInterval(loadSuggestions, 800);
  input.addEventListener('keydown', (ev) => { if (ev.key === 'Enter' && !ev.isComposing) submit(); });
}
reset.onclick = () => { if (playing) playing.stop(); history = []; started = false; log.replaceChildren(); welcome(); };
// ---- 원문 보기 서랍: 문서 글자는 모두 textContent로만 넣는다
const drawer = $('clDoc');
function closeDoc() { if (drawer) drawer.hidden = true; }
const KIND_NOTE = { image_stats: '영상 코드가 계산한 값', seg_info: '분할 라벨 정보', viewer_state: '뷰어 상태', quote_only: '원문 미저장 (인용 전용)', fact_sheet: '사례 사실표', full_text: '저장된 원문' };
function safeUrl(u) { return typeof u === 'string' && /^https:\/\//.test(u) ? u : null; }
async function openDoc(c) {
  if (!drawer) return;
  const body = $('clDocBody'), title = $('clDocTitle');
  drawer.hidden = false; body.replaceChildren(el('p', 'dmuted', '불러오는 중…')); title.textContent = String(c.title || c.id);
  let d;
  try {
    const r = await fetch('/api/document/' + encodeURIComponent(c.id));
    if (r.status === 404) throw new Error('등록된 문서가 아니라서 열 수 없어요.');
    if (!r.ok) throw new Error('HTTP ' + r.status);
    d = await r.json();
  } catch (e) { body.replaceChildren(el('p', 'bad', String(e.message))); return; }
  body.replaceChildren(); title.textContent = String(d.title || d.id);
  const meta = el('dl', 'dmeta');
  const add = (k, v) => { if (v === null || v === undefined || v === '') return; meta.append(el('dt', '', k), el('dd', '', String(v))); };
  add('수준', d.level ? 'L' + d.level : null); add('종류', KIND_NOTE[d.kind] || d.kind); add('라이선스', d.licence); add('DOI', d.doi); add('가져온 날짜', d.retrieved_at);
  body.appendChild(meta);
  const url = safeUrl(d.source_url);
  if (url) { const a = el('a', 'dlink', '원문 열기 ↗'); a.href = url; a.target = '_blank'; a.rel = 'noopener noreferrer'; body.appendChild(a); }
  if (d.note) body.appendChild(el('p', 'dnote', d.note));
  if (typeof d.text === 'string') {
    const pre = el('pre', 'dtext'), h = Array.isArray(d.highlight) ? d.highlight : null;
    if (h && h[0] >= 0 && h[1] <= d.text.length && h[0] < h[1]) {
      const mk = el('mark', '', d.text.slice(h[0], h[1]));
      pre.append(document.createTextNode(d.text.slice(0, h[0])), mk, document.createTextNode(d.text.slice(h[1])));
      body.appendChild(pre);
      mk.scrollIntoView({ block: 'center' });
    } else {
      if (d.chunk_text) { body.appendChild(el('div', 'dh', '인용된 부분')); const q = el('pre', 'dtext'); q.appendChild(el('mark', '', d.chunk_text)); body.appendChild(q); body.appendChild(el('div', 'dh', '문서 전체')); }
      pre.textContent = d.text; body.appendChild(pre);
    }
  } else if (d.chunk_text) {
    body.appendChild(el('div', 'dh', '인용된 부분')); const q = el('pre', 'dtext'); q.appendChild(el('mark', '', d.chunk_text)); body.appendChild(q);
  } else if (d.quote_only) body.appendChild(el('p', 'dmuted', '이 문서는 원문을 저장하지 않아요. 위 링크에서 원문을 확인하세요.'));
}
if (drawer) { $('clDocClose').onclick = closeDoc; document.addEventListener('keydown', (ev) => { if (ev.key === 'Escape') closeDoc(); }); }

// ---- 패널 너비 조절과 글자 크기: 값은 localStorage에 저장한다
const cols = document.querySelector('main.cols'), handle = $('clResize'), right = $('right') || document.getElementById('right');
const FONT_STEPS = [0.88, 1, 1.15, 1.3, 1.5];
const store = { get(k) { try { return localStorage.getItem(k); } catch (e) { return null; } }, set(k, v) { try { localStorage.setItem(k, String(v)); } catch (e) { /* private mode */ } } };
const defaultW = () => (window.innerWidth <= 1300 ? 330 : 380);
const MIN_VIEW = 560;                                         // the 3D view keeps at least this width so its overlay buttons do not overlap
const maxW = () => { const l = document.getElementById('left'), lw = l ? l.getBoundingClientRect().width : 300;
  return Math.max(defaultW(), Math.min(Math.round(window.innerWidth * 0.6), Math.round(window.innerWidth - lw - 48 - MIN_VIEW))); };
const clampW = (w) => Math.min(maxW(), Math.max(defaultW(), Math.round(w)));
function setWidth(w, save) {
  if (!cols) return;
  if (w === null) { cols.style.removeProperty('--cp-w'); if (save) store.set('cl.copilot.width', ''); }
  else { w = clampW(w); cols.style.setProperty('--cp-w', w + 'px'); if (save) store.set('cl.copilot.width', w); }
  if (handle) handle.setAttribute('aria-valuenow', String(right ? Math.round(right.getBoundingClientRect().width) : 0));
}
if (handle && cols && right) {
  const saved = parseInt(store.get('cl.copilot.width'), 10);
  if (saved > 0) setWidth(saved, false);
  handle.addEventListener('pointerdown', (ev) => {
    ev.preventDefault();
    const x0 = ev.clientX, w0 = right.getBoundingClientRect().width;
    handle.setPointerCapture(ev.pointerId); handle.classList.add('drag'); document.body.classList.add('cp-dragging');
    const move = (e) => setWidth(w0 + (x0 - e.clientX), false);
    const up = () => {
      handle.removeEventListener('pointermove', move); handle.removeEventListener('pointerup', up); handle.removeEventListener('pointercancel', up);
      handle.classList.remove('drag'); document.body.classList.remove('cp-dragging');
      const w = parseInt(cols.style.getPropertyValue('--cp-w'), 10);
      if (w > 0) store.set('cl.copilot.width', w);
    };
    handle.addEventListener('pointermove', move); handle.addEventListener('pointerup', up); handle.addEventListener('pointercancel', up);
  });
  handle.addEventListener('dblclick', () => setWidth(null, true));
  handle.addEventListener('keydown', (ev) => {
    if (ev.key !== 'ArrowLeft' && ev.key !== 'ArrowRight') return;
    ev.preventDefault();
    setWidth(right.getBoundingClientRect().width + (ev.key === 'ArrowLeft' ? 24 : -24), true);
  });
  window.addEventListener('resize', () => { const w = parseInt(cols.style.getPropertyValue('--cp-w'), 10); if (w > 0) setWidth(w, false); });
}
let fontIdx = 1;
const fDown = $('clFontDown'), fUp = $('clFontUp');
function setFont(i, save) {
  fontIdx = Math.min(FONT_STEPS.length - 1, Math.max(0, i));
  if (right) right.style.setProperty('--cl-scale', String(FONT_STEPS[fontIdx]));
  if (fDown) fDown.disabled = fontIdx === 0;
  if (fUp) fUp.disabled = fontIdx === FONT_STEPS.length - 1;
  if (save) store.set('cl.copilot.font', fontIdx);
}
{ const f = parseInt(store.get('cl.copilot.font'), 10); setFont(f >= 0 && f < FONT_STEPS.length ? f : 1, false); }
if (fDown) fDown.onclick = () => setFont(fontIdx - 1, true);
if (fUp) fUp.onclick = () => setFont(fontIdx + 1, true);
if (location.protocol === 'http:' || location.protocol === 'https:') {
  fetch(location.pathname, { method: 'HEAD', cache: 'no-store' }).catch(() => null).then((r) => {
    if (r && r.headers.get('X-CaseLens-Backend') === '1') activate();
    welcome();
  });
} else welcome();
})();
