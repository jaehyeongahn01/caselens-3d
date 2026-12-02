/* CaseLens 3D guided tour: 읽기 전용 오버레이. 뷰어, Copilot, 네트워크를 건드리지 않는다 (fetch/WebSocket/CaseLens.execute 사용 안 함). */
(() => {
'use strict';
const KEY = 'cl.tour.v1';
const TOUR_VERSION = 1;                       // 큰 UI 개편 때 올리면 저장된 v가 더 작은 사용자에게 다시 자동 표시된다
const PAD = 6;
const store = { get(k) { try { return localStorage.getItem(k); } catch (e) { return null; } }, set(k, v) { try { localStorage.setItem(k, String(v)); return true; } catch (e) { return false; } } };
let memSeen = false;                          // localStorage를 못 쓰는 환경: 이번 페이지 로드에서만 한 번
const seen = () => {
  if (memSeen) return true;
  const raw = store.get(KEY); if (!raw) return false;
  try { const o = JSON.parse(raw); return !!o && Number(o.v) >= TOUR_VERSION; } catch (e) { return false; }
};
const markSeen = (state) => {
  memSeen = true;
  store.set(KEY, JSON.stringify({ v: TOUR_VERSION, state, at: new Date().toISOString() }));
};

const $ = (id) => document.getElementById(id);
const lastOf = (sel) => () => { const all = document.querySelectorAll(sel); return all.length ? all[all.length - 1] : null; };
const STEPS = [
  { id: 'case', title: '증례 선택', targets: ['#left .pick'],
    text: '왼쪽에서 증례를 고르고, 수술 전/중 영상을 전환해요. 위쪽 탭의 +로 증례를 더 열고 \'분할\'로 두 증례를 나란히 비교할 수 있어요.',
    fallbackTargets: ['#tabbar'],
    fallbackText: '위쪽 탭과 + 버튼으로 증례를 열고 바꿔요. 왼쪽 증례 패널은 \'사이드바\' 버튼으로 열 수 있어요.' },
  { id: 'view3d', title: '3D 뇌 MRI 조작', targets: ['#workspace .pane.active .p-view', '#workspace .pane .p-view'],
    text: '아래 도구에서 회전·이동·확대를 고르고 드래그하세요. 휠은 확대/축소, 우클릭 드래그는 이동이에요. 위쪽 버튼으로 뇌·뇌실·두피·종양 표시를 켜고 끌 수 있고, 3D를 클릭하면 그 위치의 단면으로 이동해요.' },
  { id: 'slices', title: 'MRI 단면 탐색', targets: ['#workspace .pane.active .p-slicesCard', '#workspace .pane .p-slicesCard'],
    text: '축상·관상·시상 단면을 함께 봐요. MRI 종류와 큰 화면 방향을 바꾸고, 휠로 확대, Shift+드래그로 이동, 더블클릭으로 초기화해요. 단면을 클릭하면 그 위치로 이동해요.' },
  { id: 'copilot', title: 'AI Copilot에게 질문', targets: ['#clSugChips:not([hidden])', '#clChatLog .sugs', '#right .inrow', '#right'],
    text: '이런 질문을 할 수 있어요.',
    list: ['증례 사실: "종양 위치와 부피는?"', '일반 개념: "WHO 등급이 뭐예요?"', '화면 조작: "관상 단면을 크게 보여줘"', '두 증례 비교: "열린 두 증례의 진단을 비교해 주세요"'],
    after: '아래 추천 질문을 눌러도 돼요. 투어 중에는 질문이 전송되지 않아요.',
    offlineNote: 'AI Copilot은 백엔드가 연결되어 있을 때 사용할 수 있어요.' },
  { id: 'sources', title: '답변 출처 확인', targets: [lastOf('#clChatLog .evid'), lastOf('#clChatLog button.cite'), '#clChatLog', '#right'],
    text: '답변 속 번호를 누르면 원문이 오른쪽에 열려요. 답변 아래 \'근거\' 카드에는 근거 등급이 표시돼요. 근거가 없는 내용은 \'확인 불가\'로 답해요.',
    example: true },
];

let root = null, hole = null, pop = null, live = null, titleEl = null, bodyEl = null, prog = null, prevBtn = null, nextBtn = null, skipBtn = null;
let idx = 0, active = false, raf = 0, lastKey = '', returnFocus = null, autoTimer = 0;

function visible(el) {
  if (!el || !el.isConnected) return false;
  const r = el.getBoundingClientRect();
  if (r.width < 2 || r.height < 2) return false;
  const cs = getComputedStyle(el);
  return cs.visibility !== 'hidden' && cs.display !== 'none';
}
function pick(list) {
  for (const t of list || []) {
    let el = null;
    try { el = typeof t === 'function' ? t() : document.querySelector(t); } catch (e) { el = null; }
    if (visible(el)) return el;
  }
  return null;
}
function resolve(step) {
  let el = pick(step.targets), fallback = false;
  if (!el && step.fallbackTargets) { el = pick(step.fallbackTargets); fallback = !!el; }
  return { el, fallback };
}

function css() {
  if ($('clTourCss')) return;
  const s = document.createElement('style'); s.id = 'clTourCss';
  s.textContent = `
#clTour { position: fixed; inset: 0; z-index: 1000; }
#clTour .tour-block { position: absolute; inset: 0; background: transparent; }
#clTour.nohole .tour-block { background: rgba(11,16,32,.55); }
#clTour .tour-hole { position: absolute; border-radius: 12px; box-shadow: 0 0 0 9999px rgba(11,16,32,.55); outline: 2px solid var(--accent); pointer-events: none; }
#clTour.nohole .tour-hole { display: none; }
#clTour .tour-pop { position: absolute; width: 340px; max-width: calc(100vw - 24px); max-height: calc(100vh - 24px); overflow: auto; background: var(--card); border: 1px solid var(--line); border-radius: 12px;
  box-shadow: 0 10px 30px rgba(20,24,50,.14); padding: 14px 16px; color: var(--ink2); font-size: 12.5px; line-height: 1.55; }
#clTour .tour-pop h3 { margin: 0 0 6px; font-size: 14px; color: var(--ink); }
#clTour .tour-pop p { margin: 0 0 8px; }
#clTour .tour-pop ul { margin: 0 0 8px; padding-left: 18px; }
#clTour .tour-pop .tour-note { color: var(--ink3); }
#clTour .tour-pop .tour-ex { background: var(--accent-soft); border-radius: 8px; padding: 8px 10px; margin: 0 0 8px; }
#clTour .tour-pop .tour-ex b { color: var(--accent); }
#clTour .tour-foot { display: flex; align-items: center; gap: 6px; margin-top: 10px; }
#clTour .tour-prog { color: var(--ink3); margin-right: auto; }
#clTour .tour-foot button { background: #fff; border: 1px solid var(--line); border-radius: 8px; padding: 5px 12px; cursor: pointer; }
#clTour .tour-foot button:hover { background: var(--line2); }
#clTour .tour-foot button.primary { background: var(--accent); border-color: var(--accent); color: #fff; }
#clTour .tour-foot button.primary:hover { background: #4338ca; }
#clTour .tour-foot button.link { border-color: transparent; background: none; color: var(--ink3); padding: 5px 6px; }
#clTour .tour-foot button:disabled { opacity: .4; cursor: default; }
#clTour .tour-sr { position: absolute; width: 1px; height: 1px; overflow: hidden; clip: rect(0 0 0 0); }
`;
  document.head.appendChild(s);
}

function build() {
  css();
  root = document.createElement('div'); root.id = 'clTour';
  root.innerHTML = '<div class="tour-block" aria-hidden="true"></div><div class="tour-hole" aria-hidden="true"></div>' +
    '<div class="tour-pop" role="dialog" aria-modal="true" aria-labelledby="clTourTitle"><h3 id="clTourTitle"></h3><div class="tour-body"></div>' +
    '<div class="tour-foot"><span class="tour-prog"></span><button type="button" class="link" data-a="skip">건너뛰기</button><button type="button" data-a="prev">이전</button><button type="button" class="primary" data-a="next">다음</button></div></div>' +
    '<div class="tour-sr" aria-live="polite"></div>';
  document.body.appendChild(root);
  hole = root.querySelector('.tour-hole'); pop = root.querySelector('.tour-pop'); titleEl = root.querySelector('h3');
  bodyEl = root.querySelector('.tour-body'); prog = root.querySelector('.tour-prog'); live = root.querySelector('.tour-sr');
  prevBtn = root.querySelector('[data-a=prev]'); nextBtn = root.querySelector('[data-a=next]'); skipBtn = root.querySelector('[data-a=skip]');
  prevBtn.addEventListener('click', () => go(-1)); nextBtn.addEventListener('click', () => go(1)); skipBtn.addEventListener('click', () => finish('skipped'));
  root.addEventListener('mousedown', (e) => { if (!pop.contains(e.target)) e.preventDefault(); });
}

function render() {
  const st = STEPS[idx], { el, fallback } = resolve(st);
  titleEl.textContent = st.title;
  bodyEl.textContent = '';
  const add = (tag, text, cls) => { const n = document.createElement(tag); n.textContent = text; if (cls) n.className = cls; bodyEl.appendChild(n); return n; };
  add('p', fallback ? st.fallbackText : st.text);
  if (st.list) { const ul = document.createElement('ul'); st.list.forEach((t) => { const li = document.createElement('li'); li.textContent = t; ul.appendChild(li); }); bodyEl.appendChild(ul); }
  if (st.after) add('p', st.after);
  if (st.id === 'copilot') { const inp = $('clChatInput'); if (inp && inp.disabled) add('p', st.offlineNote, 'tour-note'); }
  if (st.example) {
    const real = el && (el.matches('.evid') || el.matches('button.cite'));
    if (!real) {
      const ex = document.createElement('div'); ex.className = 'tour-ex';
      ex.innerHTML = '<b>예시</b> 본문 번호 [1] → 근거 카드<br>L1 증례 사실표 · L2 논문 · L3 문헌';
      bodyEl.appendChild(ex);
      add('p', '질문하면 실제 답변 아래에 이런 근거 카드가 나타나요. (예시이고, 실제 답변이 아니에요)', 'tour-note');
    }
  }
  if (!el) add('p', '(지금 화면에는 이 영역이 보이지 않아요)', 'tour-note');
  prog.textContent = (idx + 1) + ' / ' + STEPS.length;
  prevBtn.disabled = idx === 0;
  nextBtn.textContent = idx === STEPS.length - 1 ? '완료' : '다음';
  live.textContent = (idx + 1) + '/' + STEPS.length + ' ' + st.title;
  root.dataset.step = st.id;
  if (el) { try { el.scrollIntoView({ block: 'nearest', inline: 'nearest' }); } catch (e) { /* ignore */ } }
  lastKey = ''; place();
}

function place() {
  if (!active) return;
  const st = STEPS[idx], { el } = resolve(st);
  let key = 'none';
  let r = null;
  if (el) {
    const b = el.getBoundingClientRect();
    r = { l: Math.round(b.left * 10) / 10, t: Math.round(b.top * 10) / 10, w: Math.round(b.width * 10) / 10, h: Math.round(b.height * 10) / 10 };
    key = [r.l, r.t, r.w, r.h].join(',');
  }
  key += '|' + innerWidth + 'x' + innerHeight + '|' + pop.offsetWidth + 'x' + pop.offsetHeight + '|' + (el && el.classList.contains('pick') ? 1 : 0) + '|' + (el ? el.id || el.className : '');
  if (key === lastKey) return;
  lastKey = key;
  const pw = pop.offsetWidth, ph = pop.offsetHeight, vw = innerWidth, vh = innerHeight, M = 12;
  let x, y;
  if (!r) {
    root.classList.add('nohole');
    x = (vw - pw) / 2; y = Math.max(M, (vh - ph) / 2);
  } else {
    root.classList.remove('nohole');
    hole.style.left = (r.l - PAD) + 'px'; hole.style.top = (r.t - PAD) + 'px';
    hole.style.width = (r.w + PAD * 2) + 'px'; hole.style.height = (r.h + PAD * 2) + 'px';
    const L = r.l - PAD, T = r.t - PAD, R = r.l + r.w + PAD, B = r.t + r.h + PAD, gap = 12;
    const cy = Math.min(Math.max(M, T), vh - ph - M), cx = Math.min(Math.max(M, L), vw - pw - M);
    if (R + gap + pw <= vw - M) { x = R + gap; y = cy; }
    else if (L - gap - pw >= M) { x = L - gap - pw; y = cy; }
    else if (B + gap + ph <= vh - M) { x = cx; y = B + gap; }
    else if (T - gap - ph >= M) { x = cx; y = T - gap - ph; }
    else { x = Math.min(Math.max(M, L), vw - pw - M); y = vh - ph - M; }   // 대상이 매우 크면 팝오버를 아래쪽에 겹쳐 둔다
  }
  pop.style.left = Math.max(M, Math.round(x)) + 'px'; pop.style.top = Math.max(M, Math.round(y)) + 'px';
}
function loop() { if (!active) return; if (!document.hidden) place(); raf = requestAnimationFrame(loop); }

function go(d) {
  const n = idx + d;
  if (n < 0) return;
  if (n >= STEPS.length) { finish('done'); return; }
  idx = n; render();
  if (document.activeElement === prevBtn && prevBtn.disabled) nextBtn.focus();
}

function onKey(e) {
  if (!active) return;
  const k = e.key, onBtn = pop.contains(document.activeElement) && document.activeElement.tagName === 'BUTTON';
  if (k === 'Escape') { e.preventDefault(); e.stopPropagation(); finish('skipped'); }
  else if (k === 'ArrowRight') { e.preventDefault(); e.stopPropagation(); go(1); }
  else if (k === 'ArrowLeft') { e.preventDefault(); e.stopPropagation(); go(-1); }
  else if (k === 'Enter' && !onBtn) { e.preventDefault(); e.stopPropagation(); go(1); }
  else if (k === 'Tab') {
    const btns = [skipBtn, prevBtn, nextBtn].filter((b) => !b.disabled), i = btns.indexOf(document.activeElement);
    e.preventDefault(); e.stopPropagation();
    btns[(i + (e.shiftKey ? -1 : 1) + btns.length) % btns.length].focus();
  }
  else if (!onBtn || k.length === 1) e.stopPropagation();   // 투어 밖 단축키가 반응하지 않게 한다
}
function onFocusIn(e) { if (active && !pop.contains(e.target)) nextBtn.focus(); }

function start() {
  if (active) { idx = 0; render(); nextBtn.focus(); return true; }
  const help = $('helpPop'), hb = $('helpBtn');
  if (help) help.classList.remove('open'); if (hb) hb.setAttribute('aria-expanded', 'false');
  returnFocus = document.activeElement && document.activeElement !== document.body ? document.activeElement : null;
  if (!root) build();
  root.hidden = false; root.style.display = '';
  active = true; idx = 0;
  window.addEventListener('keydown', onKey, true);
  document.addEventListener('focusin', onFocusIn, true);
  render(); nextBtn.focus();
  raf = requestAnimationFrame(loop);
  return true;
}
function stop() {
  if (!active) return;
  active = false; cancelAnimationFrame(raf);
  window.removeEventListener('keydown', onKey, true);
  document.removeEventListener('focusin', onFocusIn, true);
  root.style.display = 'none';
  const back = returnFocus && returnFocus.isConnected && returnFocus !== document.body ? returnFocus : $('helpBtn');
  if (back && back.focus) back.focus();
  returnFocus = null;
}
function finish(state) { markSeen(state); stop(); }

function ready() {
  const l = $('loading');
  return !!(window.CaseWorkspace && window.CaseWorkspace.ready && l && l.style.display === 'none');
}
function auto() {
  if (seen()) return;
  let tries = 0;
  const t = setInterval(() => {
    if (++tries > 600 || active) { clearInterval(t); return; }
    if (!ready()) return;
    clearInterval(t);
    autoTimer = setTimeout(() => { if (!active && !seen()) start(); }, 250);
  }, 200);
}

const hb = $('helpTour');
if (hb) hb.addEventListener('click', () => start());
window.CaseTour = Object.freeze({ start, stop, isActive: () => active, TOUR_VERSION, KEY, get step() { return idx; }, steps: STEPS.length });
auto();
})();
