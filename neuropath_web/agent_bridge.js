/* CaseLens agent bridge: connects this viewer to the backend (WebSocket /ws/viewer, HTTP polling as fallback).
   Does nothing on file:// or when no backend answers. Commands go through window.CaseLens.execute only.
   Transport states: connecting -> ws (polling off) | retry (backoff) | polling (WS retried every 15-30 s) | paused (tab hidden) | closed (page left).
   Each tab has its own session id (sessionStorage); the server routes commands by it. */
(function () {
'use strict';
if (location.protocol !== 'http:' && location.protocol !== 'https:') return;
if (!window.CaseLens) return;
const SESSION_HEADER = 'X-CaseLens-Session';
function makeSession() {
  try {
    const old = sessionStorage.getItem('cl_session');
    if (old && /^[A-Za-z0-9_-]{16,64}$/.test(old)) return old;
  } catch (e) { /* storage blocked: a per-load id still works */ }
  const a = new Uint8Array(16);
  if (window.crypto && crypto.getRandomValues) crypto.getRandomValues(a); else for (let i = 0; i < 16; i++) a[i] = Math.floor(Math.random() * 256);
  const id = Array.from(a, (b) => b.toString(16).padStart(2, '0')).join('');
  try { sessionStorage.setItem('cl_session', id); } catch (e) { /* ignore */ }
  return id;
}
const session = makeSession();
const viewerId = 'viewer-' + Math.random().toString(36).slice(2, 10);
const WS_URL = (location.protocol === 'https:' ? 'wss://' : 'ws://') + location.host + '/ws/viewer';
const CFG = window.CASELENS_BRIDGE_TEST || {};     // timing overrides, only set by tests
const MAX_BACKOFF = 5000, WS_FAILS_BEFORE_POLL = 3, DONE_MAX = 200;
const WS_RETRY_MIN = CFG.wsRetryMin || 15000, WS_RETRY_SPREAD = CFG.wsRetrySpread || 15000, HIDDEN_POLL_SLEEP = CFG.hiddenPollSleep || 15000;
const WS_STABLE_MS = CFG.wsStable || 10000;      // a socket must stay open this long to count as stable
let stableTimer = null;
let ws = null, backoff = 250, wsFails = 0, pushTimer = null, lastPushed = '', checkTimer = null, retryTimer = null, wsRetryTimer = null;
let pollAbort = null, pollWake = null, closed = false, started = false;
const done = new Map();       // command id -> promise of its reply, the last DONE_MAX commands (a repeated id is answered, not executed again)
const status = { transport: null, connected: false, commands: 0, state: 'connecting', session, polls: 0, duplicates: 0, stale: 0 };
window.CaseLensBridge = { get status() { return Object.assign({}, status); }, session, headers() { return { [SESSION_HEADER]: session }; } };
const hidden = () => document.hidden === true;
const jsonHeaders = () => ({ 'Content-Type': 'application/json', [SESSION_HEADER]: session });
function curState() { try { return window.CaseLens.getState(); } catch (e) { return null; } }
function curCase() { const s = curState(); return s && s.case ? s.case.id : null; }
function setState(s) { status.state = hidden() && (s === 'ws' || s === 'polling') ? 'paused' : s; }
function stale(id, message) {
  status.stale++;
  return { type: 'reply', id, ok: false, error: { code: 'stale_command', message }, state: curState() || {}, case_id: curCase(), session_id: session };
}
async function execute(msg, recvAt) {
  let rep;
  const age = (Number(msg.age_ms) || 0) + (performance.now() - recvAt);   // time spent waiting, no wall-clock comparison with the server
  if (Number.isFinite(msg.ttl_ms) && age > msg.ttl_ms) rep = stale(msg.id, 'command expired before it ran');
  else {
    const cmd = { id: msg.id, name: msg.name, args: msg.args, case_id: typeof msg.case_id === 'string' ? msg.case_id : undefined };
    if (msg.viewer === 'left' || msg.viewer === 'right') cmd.viewer = msg.viewer;      // no viewer field (old server): the active panel
    const r = await window.CaseLens.execute(cmd);
    if (r.error && r.error.code === 'stale_command') status.stale++; else status.commands++;   // the viewer checks the case after its busy check
    // the reply's state is the target panel's schema-1 state, and `viewer` names that panel
    rep = { type: 'reply', id: msg.id, ok: r.ok, error: r.error, state: r.state, case_id: r.state && r.state.case ? r.state.case.id : curCase(), session_id: session };
    if (r.viewer === 'left' || r.viewer === 'right') rep.viewer = r.viewer;
    if (Number.isInteger(msg.seq) && msg.seq >= 0) rep.seq = msg.seq;
  }
  return rep;
}
// A repeated id (also one still running) gets the same answer and is not executed again. The viewer's own busy check
// handles commands that arrive while a case loads, so commands are not queued behind each other here.
function handle(msg) {
  if (!msg || msg.type !== 'command' || typeof msg.id !== 'string') return Promise.resolve(null);
  const dup = done.get(msg.id);
  if (dup) { status.duplicates++; return dup; }
  const p = execute(msg, performance.now());
  done.set(msg.id, p);
  if (done.size > DONE_MAX) done.delete(done.keys().next().value);
  return p;
}
function sendState(force) {
  const st = curState();
  if (!st) return;
  const s = JSON.stringify(st);
  if (!force && s === lastPushed) return;
  lastPushed = s;
  const body = JSON.stringify({ type: 'state', state: st, case_id: curCase() });
  if (ws && ws.readyState === 1) ws.send(body);
  else if (status.transport === 'poll') fetch('/api/viewer/state', { method: 'POST', headers: jsonHeaders(), body }).catch(() => {});
}
function pushState() {
  clearTimeout(pushTimer);
  pushTimer = setTimeout(() => { if (!closed) sendState(false); }, 300);
}
// user-made changes (sliders, orbit, case switch) are noticed by a light check, only while connected and visible
function startCheck() { if (checkTimer === null && !closed && !hidden()) checkTimer = setInterval(() => { if (status.connected) pushState(); }, 1000); }
function stopCheck() { clearInterval(checkTimer); checkTimer = null; clearTimeout(pushTimer); }
function connect() {
  if (closed || ws) return;
  clearTimeout(retryTimer); retryTimer = null;
  let opened = false, sock;
  try { sock = new WebSocket(WS_URL); } catch (e) { return failed(false); }
  ws = sock;
  setState(status.transport === 'poll' ? 'polling' : 'connecting');
  sock.onopen = () => {
    if (ws !== sock) return;
    opened = true; status.transport = 'ws'; status.connected = true; setState('ws');
    // An open socket is not yet a good one: it may drop again at once. Failure counters reset and polling stops
    // only after it stayed open WS_STABLE_MS. Until then polling (if it runs) keeps carrying the traffic.
    clearTimeout(stableTimer);
    stableTimer = setTimeout(() => {
      stableTimer = null;
      if (ws !== sock || sock.readyState !== 1) return;
      backoff = 250; wsFails = 0;
      stopPolling(); status.transport = 'ws'; status.connected = true;
      clearTimeout(wsRetryTimer); wsRetryTimer = null;
    }, WS_STABLE_MS);
    const st = curState() || {}; lastPushed = JSON.stringify(st);
    sock.send(JSON.stringify({ type: 'hello', viewer_id: viewerId, session_id: session, case_id: curCase(), state: st }));
    startCheck();
  };
  sock.onmessage = async (ev) => {
    let msg; try { msg = JSON.parse(ev.data); } catch (e) { return; }
    const rep = await handle(msg);
    if (rep && ws === sock && sock.readyState === 1) sock.send(JSON.stringify(rep));
  };
  sock.onclose = () => {
    if (ws !== sock) return;
    ws = null;
    clearTimeout(stableTimer); stableTimer = null;
    if (status.transport === 'ws') { status.transport = pollAbort ? 'poll' : null; status.connected = !!pollAbort; }
    if (!closed) failed(opened);
  };
  sock.onerror = () => {};
}
function failed(opened) {
  if (closed) return;
  if (pollAbort) { scheduleWsRetry(); return; }          // polling already carries the traffic
  // a failed connect and a socket that opened but dropped before it was stable both count; polling starts after 3 in a row
  if (++wsFails >= WS_FAILS_BEFORE_POLL) { startPolling(); scheduleWsRetry(); return; }
  setState('retry');
  clearTimeout(retryTimer);
  retryTimer = setTimeout(connect, backoff);
  backoff = Math.min(MAX_BACKOFF, backoff * 2);
}
function scheduleWsRetry() {
  if (closed || wsRetryTimer !== null) return;
  wsRetryTimer = setTimeout(() => { wsRetryTimer = null; connect(); }, WS_RETRY_MIN + Math.random() * WS_RETRY_SPREAD);
}
function sleep(ms) {
  return new Promise((res) => { const t = setTimeout(res, ms); pollWake = () => { clearTimeout(t); res(); }; });
}
function stopPolling() {
  if (pollAbort) pollAbort.abort();
  pollAbort = null;
  if (pollWake) pollWake();
  if (status.transport === 'poll') status.transport = null;
}
async function startPolling() {
  if (pollAbort || closed) return;
  const ac = pollAbort = new AbortController();
  status.transport = 'poll'; setState('polling');
  lastPushed = ''; startCheck();      // the first check pushes the state, so the server knows this tab's case
  while (!ac.signal.aborted && !closed) {
    try {
      status.polls++;
      const r = await fetch('/api/viewer/poll', { headers: { [SESSION_HEADER]: session }, signal: ac.signal });
      if (ac.signal.aborted) break;
      status.connected = r.ok;
      if (r.status === 200) {
        const rep = await handle(await r.json());
        if (rep && !ac.signal.aborted) await fetch('/api/viewer/reply', { method: 'POST', headers: jsonHeaders(), body: JSON.stringify(rep), signal: ac.signal });
      } else if (!r.ok) await sleep(MAX_BACKOFF);             // 4xx/5xx: back off
      else if (hidden()) await sleep(HIDDEN_POLL_SLEEP);     // hidden tab: slow polling (a visibility change wakes it)
    } catch (e) {
      if (ac.signal.aborted) break;
      status.connected = false;
      await sleep(MAX_BACKOFF);
    }
  }
  if (pollAbort === ac) pollAbort = null;
}
function onVisibility() {
  if (closed || !started) return;
  if (hidden()) {
    stopCheck();
    if (status.state === 'ws' || status.state === 'polling') status.state = 'paused';
    return;
  }
  // back in view: resync now instead of waiting for the next check, reconnect without waiting for a backoff
  setState(status.transport === 'ws' ? 'ws' : status.transport === 'poll' ? 'polling' : 'connecting');
  startCheck();
  if (status.connected) sendState(false);
  if (!ws) { clearTimeout(retryTimer); retryTimer = null; clearTimeout(wsRetryTimer); wsRetryTimer = null; backoff = 250; connect(); }
  if (pollWake) pollWake();
}
function shutdown() {
  closed = true; status.state = 'closed'; status.connected = false;
  stopCheck();
  clearTimeout(retryTimer); clearTimeout(wsRetryTimer); clearTimeout(stableTimer); retryTimer = wsRetryTimer = stableTimer = null;
  stopPolling(); status.transport = null;
  if (ws) { const s = ws; ws = null; try { s.close(1000); } catch (e) { /* already closed */ } }
}
function begin() {
  if (started && !closed) return;
  started = true; closed = false; backoff = 250; wsFails = 0; status.state = 'connecting';
  connect();
}
document.addEventListener('visibilitychange', onVisibility);
window.addEventListener('pagehide', shutdown);
window.addEventListener('pageshow', (ev) => { if (ev.persisted && started && closed) begin(); });   // restored from the back/forward cache
// Only talk to a CaseLens backend: it marks every response with this header. A plain static server does not,
// so the page stays quiet there (no failed requests, no console errors).
fetch(location.pathname, { method: 'HEAD', cache: 'no-store' })
  .then((r) => { if (r.headers.get('X-CaseLens-Backend') === '1') begin(); })
  .catch(() => {});
})();
