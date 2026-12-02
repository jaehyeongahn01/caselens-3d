/* 다중 증례 탭과 좌우 분할 (1~2단계). 탭 목록, 레이아웃, 패널 지정은 sessionStorage(cl_workspace)에만 둔다.
   패널(Viewer)은 최대 2개(왼쪽/오른쪽)이고 탭은 직렬화 가능한 스냅샷만 가진다. 디코딩된 볼륨은 저장하지 않는다.
   두 패널 사이에는 좌표, 카메라, 슬라이스 동기화가 없다. */
(function () {
'use strict';
const KEY = 'cl_workspace', MAX_TABS = 8, MIN_PANE = 320, DIV = 6;
const $ = (id) => document.getElementById(id);
const VW = () => window.CaseViewers;
let tabs = [], nextId = 1, busy = false, ready = false;
let layout = { mode: 'single', ratio: 0.5, maximized: null };       // mode: single | split, maximized: null | left | right
let panels = { left: null, right: null };                           // 패널이 보여주는 탭 id
let activePanel = 'left', sideOpen = false;                         // sideOpen: 분할 중 왼쪽 사이드바를 다시 연 상태
const known = () => window.NP_CASES || [];
const tpText = (c) => { const t = ((window.NP_CASE_INDEX || {})[c] || {}).timepoint; return t === 'pre' ? '수술 전' : t === 'intra' ? '수술 중' : ''; };
const find = (id) => tabs.find((t) => t.id === id);
const split = () => layout.mode === 'split';
const sidesShown = () => (split() ? ['left', 'right'] : ['left']);
const activeTabId = () => panels[activePanel];
const clamp = (v, a, b) => Math.min(Math.max(v, a), b);
function save() {
  try { sessionStorage.setItem(KEY, JSON.stringify({ v: 1, tabs, active: activeTabId(), nextId, layout, panels, activePanel, sideOpen })); } catch (e) { /* 저장 공간이 없으면 건너뛴다 */ }
}
function load() {
  try {
    const d = JSON.parse(sessionStorage.getItem(KEY) || 'null');
    if (!d || d.v !== 1 || !Array.isArray(d.tabs)) return null;       // v1에 layout/panels 필드가 더해졌다 (없으면 단일 레이아웃)
    const ok = d.tabs.filter((t) => t && typeof t.id === 'string' && typeof t.caseId === 'string' && known().includes(t.caseId)).slice(0, MAX_TABS)
      .map((t) => ({ id: t.id, caseId: t.caseId, snap: t.snap && typeof t.snap === 'object' ? t.snap : null }));
    if (!ok.length) return null;
    const has = (id) => ok.some((t) => t.id === id);
    const out = { tabs: ok, nextId: Number.isInteger(d.nextId) ? d.nextId : ok.length + 1,
      layout: { mode: 'single', ratio: 0.5, maximized: null }, panels: { left: null, right: null }, activePanel: 'left', sideOpen: false };
    out.panels.left = has(d.panels && d.panels.left) ? d.panels.left : has(d.active) ? d.active : ok[0].id;
    const r = d.panels && d.panels.right;
    if (d.layout && d.layout.mode === 'split' && has(r) && r !== out.panels.left) {
      out.layout.mode = 'split'; out.panels.right = r;
      out.layout.ratio = typeof d.layout.ratio === 'number' && isFinite(d.layout.ratio) ? clamp(d.layout.ratio, 0.1, 0.9) : 0.5;
      out.layout.maximized = d.layout.maximized === 'left' || d.layout.maximized === 'right' ? d.layout.maximized : null;
      out.activePanel = d.activePanel === 'right' ? 'right' : 'left'; out.sideOpen = d.sideOpen === true;
    }
    return out;
  } catch (e) { return null; }
}
function say(msg) { $('tabMsg').textContent = msg || ''; }
/* ---------- 탭 막대와 패널 머리글 ---------- */
function render() {
  const list = $('tabList'); list.textContent = '';
  const act = activeTabId(), other = split() ? panels[activePanel === 'left' ? 'right' : 'left'] : null;
  for (const t of tabs) {
    const box = document.createElement('div'); box.className = 'ctab' + (t.id === act ? ' on' : t.id === other ? ' shown' : ''); box.dataset.tabId = t.id;
    box.setAttribute('role', 'tab'); box.setAttribute('aria-selected', String(t.id === act));
    const sel = document.createElement('button'); sel.className = 'tsel'; sel.type = 'button'; sel.textContent = t.caseId; sel.title = t.caseId;
    const tp = tpText(t.caseId);
    if (tp) { const b = document.createElement('span'); b.className = 'tbadge'; b.textContent = tp; sel.appendChild(b); }
    sel.addEventListener('click', () => activate(t.id));
    box.appendChild(sel);
    if (tabs.length > 1) {
      const x = document.createElement('button'); x.className = 'tx'; x.type = 'button'; x.textContent = '×';
      x.setAttribute('aria-label', t.caseId + ' 탭 닫기'); x.title = '닫기';
      x.addEventListener('click', (e) => { e.stopPropagation(); close(t.id); });
      box.appendChild(x);
    }
    list.appendChild(box);
  }
  for (const side of ['left', 'right']) {
    const v = VW() && VW().get(side), t = find(panels[side]); if (!v || !t) continue;
    const p = v.paneRoot; p.querySelector('.ptitle').textContent = t.caseId; p.querySelector('.ptp').textContent = tpText(t.caseId);
    const mx = p.querySelector('.pmax'), mxd = layout.maximized === side;
    mx.textContent = mxd ? '⤡' : '⤢'; mx.setAttribute('aria-label', mxd ? '분할 상태로 복원' : '이 패널 최대화'); mx.title = mxd ? '복원 (머리글 더블클릭)' : '최대화 (머리글 더블클릭)';
  }
  const sp = $('splitBtn'); sp.textContent = split() ? '분할 해제' : '분할'; sp.setAttribute('aria-pressed', String(split()));
  const sb = $('sideBtn'); sb.hidden = !split(); sb.setAttribute('aria-pressed', String(sideOpen));
}
/* ---------- 레이아웃 적용: 분할선 비율, 최대화, 사이드바 접기, 가려진 패널의 렌더 중지 ---------- */
function applyLayout() {
  const ws = $('workspace'), L = $('paneL'), R = VW().get('right') && VW().get('right').paneRoot, dv = $('divider');
  ws.classList.toggle('split', split());
  ws.classList.toggle('differs', split() && !!find(panels.left) && !!find(panels.right) && find(panels.left).caseId !== find(panels.right).caseId);
  document.querySelector('main.cols').classList.toggle('side-collapsed', split() && !sideOpen);
  const mx = split() ? layout.maximized : null;
  dv.hidden = !split() || !!mx;
  L.classList.toggle('maxhide', mx === 'right');
  if (R) R.classList.toggle('maxhide', mx === 'left');
  L.style.flex = split() && !mx ? layout.ratio + ' 1 0' : '';
  if (R) R.style.flex = split() && !mx ? (1 - layout.ratio) + ' 1 0' : '';
  if (mx) { L.style.flex = ''; if (R) R.style.flex = ''; }
  // 보이지 않는 패널은 렌더 루프를 멈추고, 보이는 패널은 이어서 그린다
  for (const side of ['left', 'right']) {
    const v = VW().get(side); if (!v) continue;
    const visible = split() ? (!mx || mx === side) : side === 'left';
    if (visible) v.resume(); else v.pause();
  }
  VW().setActive(activePanel);
  render();
}
function keepSnaps() {                          // 보이는(= 살아 있는) 패널의 상태를 탭 스냅샷에 저장
  if (!ready || busy) return;
  for (const side of ['left', 'right']) {
    const v = VW().get(side), t = v && find(panels[side]), s = v && v.snapshot();
    if (t && s && s.case_id === t.caseId) t.snap = s;
  }
}
let chain = Promise.resolve();
const queue = (fn) => { chain = chain.then(fn, fn); return chain; };
async function show(side, t) {                 // side 패널을 탭 t의 상태로 바꾼다
  busy = true;
  try { await VW().get(side).restore(t.snap && t.snap.case_id === t.caseId ? t.snap : { case_id: t.caseId }); }
  finally { busy = false; }
}
function setActivePanel(side) {
  if (!split() || !VW().get(side) || activePanel === side) return;
  activePanel = side; VW().setActive(side); render(); save();
}
function activate(id) {
  return queue(async () => {
    const t = find(id); if (!t || !ready) return false;
    if (id === activeTabId()) return false;
    if (split() && id === panels[activePanel === 'left' ? 'right' : 'left']) { setActivePanel(activePanel === 'left' ? 'right' : 'left'); return true; }
    keepSnaps(); panels[activePanel] = id; say(''); applyLayout(); save();
    await show(activePanel, t); keepSnaps(); applyLayout(); save(); return true;
  });
}
function open(caseId) {
  return queue(async () => {
    if (!ready) return false;
    if (!known().includes(caseId)) return false;
    if (tabs.length >= MAX_TABS) { say('탭은 최대 ' + MAX_TABS + '개까지 열 수 있어요'); return false; }
    keepSnaps();
    const t = { id: 't' + nextId++, caseId, snap: null }; tabs.push(t); panels[activePanel] = t.id; say(''); applyLayout(); save();
    await show(activePanel, t); keepSnaps(); applyLayout(); save(); return true;
  });
}
function releaseUnused(caseId) { if (!tabs.some((t) => t.caseId === caseId)) window.NP.releaseCase(caseId); }   // 다른 탭이 쓰지 않는 디코딩 사본은 해제
function close(id) {
  return queue(async () => {
    const i = tabs.findIndex((t) => t.id === id);
    if (i < 0 || tabs.length <= 1 || !ready) return false;
    keepSnaps();
    const gone = tabs[i], sides = sidesShown().filter((s) => panels[s] === id);
    tabs.splice(i, 1); say('');
    if (sides.length && split() && tabs.length < 2) {            // 남은 탭이 하나면 분할을 풀고 그 탭을 왼쪽에 둔다
      await unsplitTo(tabs[0].id);
    } else for (const side of sides) {
      const shownElsewhere = panels[side === 'left' ? 'right' : 'left'];
      const cand = [tabs[i], tabs[i - 1], ...tabs].filter((t) => t && t.id !== shownElsewhere)[0];
      panels[side] = cand.id; if (!split()) activePanel = 'left';
      applyLayout(); save(); await show(side, cand);
    }
    applyLayout(); save(); releaseUnused(gone.caseId);
    keepSnaps(); save(); return true;
  });
}
/* ---------- 분할, 최대화, 패널 닫기 ---------- */
function availableWidth() {                    // 분할하면 왼쪽 사이드바가 접히므로 그 폭은 중앙이 쓴다
  const cols = document.querySelector('main.cols');
  return cols.clientWidth - 24 - $('right').getBoundingClientRect().width - 12;
}
function doSplit() {
  return queue(async () => {
    if (!ready || split()) return false;
    if (availableWidth() < MIN_PANE * 2 + DIV + 6) { say('화면이 좁아 분할할 수 없어요'); return false; }
    keepSnaps();
    const lt = find(panels.left); let rt = tabs[tabs.indexOf(lt) + 1] || tabs[tabs.indexOf(lt) - 1];
    if (!rt) {
      if (tabs.length >= MAX_TABS) { say('탭은 최대 ' + MAX_TABS + '개까지 열 수 있어요'); return false; }
      rt = { id: 't' + nextId++, caseId: lt.caseId, snap: lt.snap ? JSON.parse(JSON.stringify(lt.snap)) : null }; tabs.push(rt);   // 같은 증례를 한 번 더 연다 (상태는 서로 독립)
    }
    say('');
    VW().create('right');
    layout = { mode: 'split', ratio: 0.5, maximized: null }; panels.right = rt.id; activePanel = 'left'; sideOpen = false;
    wirePane('right'); applyLayout(); save();
    await show('right', rt); keepSnaps(); applyLayout(); save(); return true;
  });
}
async function unsplitTo(keepId) {             // keepId 탭을 왼쪽 단일 패널로 남기고 오른쪽 패널(WebGL 컨텍스트)을 닫는다
  const t = find(keepId), wasLeft = panels.left === keepId;
  panels.left = keepId; panels.right = null;
  layout = { mode: 'single', ratio: layout.ratio, maximized: null }; activePanel = 'left'; sideOpen = false;
  VW().destroy('right');
  applyLayout(); save();
  if (!wasLeft) await show('left', t);
}
function closePanel(side) {
  return queue(async () => {
    if (!ready || !split()) return false;
    keepSnaps();
    await unsplitTo(panels[side === 'left' ? 'right' : 'left']);
    applyLayout(); keepSnaps(); save(); return true;
  });
}
const sibling = (c) => (/_pre$/.test(c) ? c.replace(/_pre$/, '_intra') : /_intra$/.test(c) ? c.replace(/_intra$/, '_pre') : null);
function place(side, caseId) {                 // side 패널에 caseId를 연다 (반대쪽 패널의 탭은 그대로). 분할이 아니면 먼저 나눈다
  return queue(async () => {
    if (!ready || (side !== 'left' && side !== 'right') || !known().includes(caseId)) return false;
    if (!split()) {
      if (availableWidth() < MIN_PANE * 2 + DIV + 6) { say('화면이 좁아 분할할 수 없어요'); return false; }
      const lt = find(panels.left);
      keepSnaps();
      const t0 = tabs.find((t) => t.id !== lt.id && t.caseId === caseId), rt = t0 || { id: 't' + nextId++, caseId, snap: null };
      if (!t0) { if (tabs.length >= MAX_TABS) { say('탭은 최대 ' + MAX_TABS + '개까지 열 수 있어요'); return false; } tabs.push(rt); }
      say(''); VW().create('right');
      layout = { mode: 'split', ratio: 0.5, maximized: null }; panels.right = rt.id; activePanel = 'left'; sideOpen = false;
      wirePane('right'); applyLayout(); save();
      await show('right', rt); keepSnaps(); applyLayout(); save(); return true;
    }
    keepSnaps();
    const other = panels[side === 'left' ? 'right' : 'left'];
    let t = tabs.find((x) => x.caseId === caseId && x.id !== other);
    if (!t) { if (tabs.length >= MAX_TABS) { say('탭은 최대 ' + MAX_TABS + '개까지 열 수 있어요'); return false; } t = { id: 't' + nextId++, caseId, snap: null }; tabs.push(t); }
    if (panels[side] === t.id) return true;
    say(''); panels[side] = t.id; applyLayout(); save();
    await show(side, t); keepSnaps(); applyLayout(); save(); return true;
  });
}
function placeSibling(side) {                  // 이 패널 증례의 반대 시점(수술 전/중)을 반대쪽 패널에 연다
  const t = find(panels[side]), sib = t && sibling(t.caseId);
  if (!sib || !known().includes(sib)) { say('반대 시점 영상이 없어요'); return Promise.resolve(false); }
  return place(side === 'left' ? 'right' : 'left', sib);
}
function setMaximized(side) {                  // side: 'left' | 'right' | null(복원)
  return queue(async () => {
    if (!ready || !split()) return false;
    layout.maximized = side === 'left' || side === 'right' ? side : null;
    if (layout.maximized) { activePanel = layout.maximized; }
    applyLayout(); save(); return true;
  });
}
function setRatio(r) {
  const w = $('workspace').clientWidth - DIV - 6, lo = Math.min(MIN_PANE / w, 0.5), hi = 1 - lo;
  layout.ratio = clamp(r, lo, hi); applyLayout(); save();
}
/* ---------- 연결: 분할선, 패널 머리글, 활성 패널 ---------- */
function wirePane(side) {
  const p = VW().get(side).paneRoot;
  p.addEventListener('pointerdown', () => setActivePanel(side), true);
  p.addEventListener('focusin', () => setActivePanel(side));
  p.querySelector('.pmax').addEventListener('click', () => setMaximized(layout.maximized === side ? null : side));
  p.querySelector('.ppair').addEventListener('click', () => placeSibling(side));
  p.querySelector('.pclose').addEventListener('click', () => closePanel(side));
  p.querySelector('.phead').addEventListener('dblclick', (e) => { if (!e.target.closest('button')) setMaximized(layout.maximized === side ? null : side); });
}
function bindDivider() {
  const dv = $('divider');
  dv.addEventListener('pointerdown', (e) => {
    e.preventDefault(); dv.setPointerCapture(e.pointerId); dv.classList.add('drag'); document.body.classList.add('ws-dragging');
    const move = (ev) => {
      const r = $('workspace').getBoundingClientRect(), w = r.width - DIV - 6;
      setRatio((ev.clientX - r.left - 3 - DIV / 2) / w);
    };
    const up = () => {
      dv.removeEventListener('pointermove', move); dv.removeEventListener('pointerup', up); dv.removeEventListener('pointercancel', up);
      dv.classList.remove('drag'); document.body.classList.remove('ws-dragging');
    };
    dv.addEventListener('pointermove', move); dv.addEventListener('pointerup', up); dv.addEventListener('pointercancel', up);
  });
  dv.addEventListener('dblclick', () => setRatio(0.5));
  dv.addEventListener('keydown', (e) => {
    if (e.key !== 'ArrowLeft' && e.key !== 'ArrowRight') return;
    e.preventDefault(); setRatio(layout.ratio + (e.key === 'ArrowLeft' ? -0.02 : 0.02));
  });
}
function buildMenu() {
  const m = $('tabMenu'); m.textContent = '';
  const qs = new URLSearchParams(location.search), showBraTS = qs.get('adv') === '1' || /^BraTS/.test(qs.get('case') || '');
  for (const n of known().filter((c) => showBraTS || !/^BraTS/.test(c))) {
    const b = document.createElement('button'); b.type = 'button'; b.setAttribute('role', 'menuitem'); b.dataset.case = n;
    const tp = tpText(n); b.textContent = tp ? n + ' · ' + tp : n;
    b.addEventListener('click', () => { m.hidden = true; open(n); });
    m.appendChild(b);
  }
}
function bind() {
  $('tabAdd').addEventListener('click', (e) => {
    e.stopPropagation();
    if (tabs.length >= MAX_TABS) { say('탭은 최대 ' + MAX_TABS + '개까지 열 수 있어요'); $('tabMenu').hidden = true; return; }
    say(''); buildMenu(); $('tabMenu').hidden = !$('tabMenu').hidden;
  });
  $('splitBtn').addEventListener('click', () => { if (split()) closePanel('right'); else doSplit(); });
  $('sideBtn').addEventListener('click', () => { sideOpen = !sideOpen; applyLayout(); save(); });
  bindDivider();
  wirePane('left');
  document.addEventListener('click', () => { $('tabMenu').hidden = true; });
  document.addEventListener('keydown', (e) => { if (e.key === 'Escape') $('tabMenu').hidden = true; });
  window.addEventListener('pagehide', () => { keepSnaps(); save(); });
  document.addEventListener('visibilitychange', () => { if (document.hidden) { keepSnaps(); save(); } });
  setInterval(() => { if (ready && !busy && !document.hidden) { keepSnaps(); save(); } }, 1000);
  // 왼쪽 증례 목록, 형제 버튼, 에이전트 load_case로 패널의 케이스가 바뀌면 그 패널의 탭이 케이스를 따라간다
  window.addEventListener('caselens:case', (e) => {
    if (!ready || busy) return;
    const side = e.detail.side === 'right' ? 'right' : 'left', t = find(panels[side]), c = e.detail.case_id;
    if (t && t.caseId !== c) { t.caseId = c; t.snap = null; applyLayout(); save(); }
  });
}
async function start() {
  bind();
  const L = () => VW().get('left');
  while (!(L() && L().C && $('loading').style.display === 'none')) await new Promise((r) => setTimeout(r, 50));
  const cur = L().C.name, saved = load();
  if (saved) {
    tabs = saved.tabs; nextId = saved.nextId; layout = saved.layout; panels = saved.panels; activePanel = saved.activePanel; sideOpen = saved.sideOpen;
    const t = find(panels.left);
    if (t.caseId === cur) { busy = true; try { if (t.snap && t.snap.case_id === cur) await L().restore(t.snap); } finally { busy = false; } }
    else { t.caseId = cur; t.snap = null; }                      // 주소의 ?case=가 저장된 왼쪽 탭과 다르면 주소를 따른다
    if (split()) {
      VW().create('right'); wirePane('right');
      const rt = find(panels.right); busy = true;
      try { await VW().get('right').restore(rt.snap && rt.snap.case_id === rt.caseId ? rt.snap : { case_id: rt.caseId }); } finally { busy = false; }
    }
  } else { tabs = [{ id: 't1', caseId: cur, snap: null }]; panels = { left: 't1', right: null }; nextId = 2; }
  ready = true; applyLayout(); keepSnaps(); save();
}
window.CaseWorkspace = Object.freeze({ MAX_TABS, MIN_PANE, open, close, activate, split: doSplit, unsplit: () => closePanel('right'), maximize: setMaximized, place, placeSibling, setRatio: (r) => queue(async () => { setRatio(r); return true; }),
  get tabs() { return tabs.map((t) => ({ id: t.id, caseId: t.caseId })); }, get active() { return activeTabId(); }, get ready() { return ready; },
  get layout() { return { mode: layout.mode, ratio: layout.ratio, maximized: layout.maximized }; }, get panels() { return { left: panels.left, right: panels.right }; },
  get activePanel() { return activePanel; }, get sideOpen() { return sideOpen; } });
start();
})();
