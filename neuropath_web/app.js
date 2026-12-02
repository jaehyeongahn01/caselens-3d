/* NeuroPath 3D Phase 1 웹 뷰어. 서버 없이 index.html을 열어도 동작해요.
   좌표는 모두 세계 좌표(mm, RAS+)예요. 데이터 배열은 RAS 순서이고 index = (i*ny + j)*nz + k 예요. */
(function () {
'use strict';

/* 데이터셋 설명(descriptor). 데이터 파일에 meta가 없으면(기존 BraTS 내보내기) 이 기본값을 쓴다.
   neuropath3d.descriptor.BRATS와 같아야 한다 (tests/test_descriptor.py가 확인). */
/* BRATS_DEFAULT_META_BEGIN */
const BRATS_DEFAULT_META = {
  "schema_version": 1, "dataset": "brats", "lab_format": "packed3", "title": "BraTS 2024 GLI",
  "notes": ["BraTS 2024 GLI에는 절제강(라벨 4)이 있는 수술 후 영상이 많아요."],
  "modalities": [
    {"key": "t1c", "canonical": "t1ce", "label": "T1ce", "note": null},
    {"key": "t1n", "canonical": "t1", "label": "T1", "note": null},
    {"key": "t2f", "canonical": "flair", "label": "FLAIR", "note": null},
    {"key": "t2w", "canonical": "t2", "label": "T2", "note": null}
  ],
  "default_modality": "t1ce",
  "labels": [
    {"id": 1, "key": "netc", "name": "NETC", "color": "#4169e1", "opacity": 0.9, "role": "tumor"},
    {"id": 2, "key": "snfh", "name": "SNFH(부종)", "color": "#ffd700", "opacity": 0.25, "role": "edema"},
    {"id": 3, "key": "et", "name": "ET", "color": "#ff2a2a", "opacity": 0.95, "role": "tumor"},
    {"id": 4, "key": "rc", "name": "RC(절제강)", "color": "#32cd32", "opacity": 0.5, "role": "cavity"}
  ],
  "focus": {"default": "core", "groups": {"core": ["netc", "et"], "all": ["netc", "snfh", "et", "rc"], "et": ["et"], "edema": ["snfh"]}},
  "features": {"atlas": true, "vessel": true, "paths": true, "head": false},
  "brain_shift_corrected": false
};
/* BRATS_DEFAULT_META_END */
const PCOL = ['#ff3df2', '#b6ff3d', '#ffa500', '#ffffff', '#7fb2ff', '#c58bff', '#9aff9a', '#ffd0d0'];
const STEP = 0.5;

/* ---------- 데이터 디코딩 ---------- */
async function unpack(b64) {
  const bin = atob(b64), u = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) u[i] = bin.charCodeAt(i);
  const stream = new Blob([u]).stream().pipeThrough(new DecompressionStream('gzip'));
  return new Uint8Array(await new Response(stream).arrayBuffer());
}
const f32 = (u8) => new Float32Array(u8.buffer, u8.byteOffset, u8.byteLength / 4);
const u32 = (u8) => new Uint32Array(u8.buffer, u8.byteOffset, u8.byteLength / 4);

function loadScript(src) {
  return new Promise((res, rej) => {
    const s = document.createElement('script'); s.src = src;
    s.onload = () => { s.remove(); res(); };            // 실행이 끝난 <script>는 떼어 낸다
    s.onerror = () => { s.remove(); rej(new Error(src + ' 를 불러오지 못했어요')); };
    document.head.appendChild(s);
  });
}

async function fetchCase(name) {
  if (!window.NP_DATA || !window.NP_DATA[name]) await loadScript('data/' + name + '.js');
  const d = window.NP_DATA[name];
  const meta = d.meta || BRATS_DEFAULT_META;
  const out = { name, meta, dims: d.dims, origin: d.origin, spacing: d.spacing, stats: d.stats, vols: {}, meshes: {} };
  // C.lab = 복셀별 라벨 id, C.brain = 뇌 마스크(0/1)로 풀어 둔다
  const raw = await unpack(d.lab);
  if (meta.lab_format === 'byte_brain') {
    out.lab = raw; out.brain = await unpack(d.brain);
  } else if (meta.lab_format === 'packed3') {
    out.lab = new Uint8Array(raw.length); out.brain = new Uint8Array(raw.length);
    for (let i = 0; i < raw.length; i++) { out.lab[i] = raw[i] & 7; out.brain[i] = (raw[i] >> 3) & 1; }
  } else throw new Error('알 수 없는 라벨 형식: ' + meta.lab_format);
  for (const m of Object.keys(d.vols)) out.vols[m] = await unpack(d.vols[m]);
  for (const k of Object.keys(d.meshes)) {
    const m = d.meshes[k];
    out.meshes[k] = m ? { v: f32(await unpack(m.v)), f: u32(await unpack(m.f)) } : null;
  }
  delete window.NP_DATA[name];          // 메모리 절약 (디코딩한 사본만 보관)
  return out;
}

const add = (a, b) => [a[0] + b[0], a[1] + b[1], a[2] + b[2]];
const sub = (a, b) => [a[0] - b[0], a[1] - b[1], a[2] - b[2]];
const mul = (a, s) => [a[0] * s, a[1] * s, a[2] * s];
const norm = (a) => Math.hypot(a[0], a[1], a[2]);
const unit = (a) => mul(a, 1 / norm(a));

function dirFromAngles(azDeg, elDeg) {
  const a = azDeg * Math.PI / 180, e = elDeg * Math.PI / 180;
  return [Math.cos(e) * Math.cos(a), Math.cos(e) * Math.sin(a), Math.sin(e)];
}

function fib(n) {
  const out = [];
  for (let i = 0; i < n; i++) {
    const t = (i + 0.5) / n, phi = Math.acos(1 - 2 * t), th = Math.PI * (1 + Math.sqrt(5)) * (i + 0.5);
    out.push([Math.cos(th) * Math.sin(phi), Math.sin(th) * Math.sin(phi), Math.cos(phi)]);
  }
  return out;
}

const hexRgb = (h) => [parseInt(h.slice(1, 3), 16), parseInt(h.slice(3, 5), 16), parseInt(h.slice(5, 7), 16)];

async function ensureAtlas() {
  if (A) return A;
  if (!atlasPromise) atlasPromise = (async () => {
    const N = window.NP_ATLAS, a = { dims: N.dims, origin: N.origin, structs: N.structs, groups: N.groups, meshesRaw: N.meshes };
    a.volC = await unpack(N.volC); a.volS = await unpack(N.volS);
    a.colors = N.structs.map((s) => hexRgb(N.groups[s.group].color));
    const [nx, ny, nz] = a.dims, map = { c: {}, s: {} }, lists = N.structs.map(() => []);
    N.structs.forEach((s) => { map[s.vol][s.val] = s.id; });
    for (const [vol, arr] of [['c', a.volC], ['s', a.volS]]) {
      const m = map[vol];
      for (let i = 0; i < nx; i++) for (let j = 0; j < ny; j++) for (let k = 0; k < nz; k++) {
        const id = (i * ny + j) * nz + k, v = arr[id]; if (!v) continue;
        const sid = m[v]; if (sid === undefined) continue;
        if (i === 0 || i === nx - 1 || j === 0 || j === ny - 1 || k === 0 || k === nz - 1 ||
            arr[id - ny * nz] !== v || arr[id + ny * nz] !== v || arr[id - nz] !== v || arr[id + nz] !== v || arr[id - 1] !== v || arr[id + 1] !== v)
          lists[sid].push(i, j, k);
      }
    }
    a.bnd = lists.map((l) => {      // 거리 계산용 경계점 (최대 약 6000개로 솎아냄)
      const n = l.length / 3, stride = Math.max(1, Math.ceil(n / 6000)), out = [];
      for (let q = 0; q < n; q += stride) out.push(a.origin[0] + l[3 * q], a.origin[1] + l[3 * q + 1], a.origin[2] + l[3 * q + 2]);
      return Float32Array.from(out);
    });
    A = a; return a;
  })();
  return atlasPromise;
}

const sName = (s) => (s.ko || s.name) + (s.side ? ' ' + s.side : '');

const VCOL = [0, 229, 255];

async function ensureVessel() {
  if (V) return V;
  if (!vesselPromise) vesselPromise = (async () => {
    if (!window.NP_VESSEL) await loadScript('data/vessel.js');
    const N = window.NP_VESSEL;
    V = { dims: N.dims, origin: N.origin, levels: N.levels, vp: await unpack(N.vp) };
    return V;
  })();
  return vesselPromise;
}

const VIEW_DIRS = {
  front: [0, 1, 0], back: [0, -1, 0], right: [1, 0, 0], left: [-1, 0, 0],
  top: [0, -0.02, 1], bottom: [0, 0.02, -1],     // 정확히 위/아래면 회전 기준이 없어 살짝 비껴 둔다
  home: [0.51, -0.67, 0.4],
};

function geom(m) {
  const g = new THREE.BufferGeometry();
  g.setAttribute('position', new THREE.BufferAttribute(m.v, 3));
  g.setIndex(new THREE.BufferAttribute(m.f, 1));
  g.computeVertexNormals();
  return g;
}

function labelSprite(text, color) {
  const c = document.createElement('canvas'); c.width = c.height = 64;
  const x = c.getContext('2d'); x.font = 'bold 48px sans-serif'; x.textAlign = 'center'; x.textBaseline = 'middle';
  x.fillStyle = color; x.fillText(text, 32, 34);
  const sp = new THREE.Sprite(new THREE.SpriteMaterial({ map: new THREE.CanvasTexture(c), depthTest: false, transparent: true }));
  sp.scale.set(14, 14, 1); return sp;
}

const SL = {
  ax: { cv: 'cAx', cap: 'capAx', name: 'Axial' },
  co: { cv: 'cCo', cap: 'capCo', name: 'Coronal' },
  sa: { cv: 'cSa', cap: 'capSa', name: 'Sagittal' },
};

const esc = (t) => String(t).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const hexNum = (h) => parseInt(h.slice(1), 16);

const tpLabel = (tp) => (tp === 'pre' ? '수술 전' : tp === 'intra' ? '수술 중' : tp ? String(tp) : '');

const backendP = (location.protocol === 'http:' || location.protocol === 'https:')
  ? fetch(location.pathname, { method: 'HEAD', cache: 'no-store' }).then((r) => r.headers.get('X-CaseLens-Backend') === '1').catch(() => false)
  : Promise.resolve(false);

/* ---------- 명령 계층 (window.CaseLens) ----------
   에이전트가 쓰는 유일한 입구. 허용 목록에 있는 명령만 실행하고, 인자를 검증하고, 범위를 벗어난 값은 고치지 않고 거절한다.
   모든 응답에 명령 실행 뒤의 상태(getState)가 들어간다. 화면 상태는 이벤트 핸들러와 같은 순서(체크박스, showL, applyVisibility, drawSlices)로 바꾼다. */
class CmdError extends Error {
  constructor(code, message) { super(message); this.code = code; }
}
const bad = (m) => new CmdError('invalid_args', m);
const oor = (m) => new CmdError('out_of_range', m);
const unav = (m) => new CmdError('unavailable', m);

const OPACITY_MIN = 0.03, OPACITY_MAX = 0.60;
const DEFAULT_STATE = { brainVisible: true, brainOpacity: 0.12, headVisible: false, headOpacity: 0.15, preset: 'home' };
const MOD_ALIAS = Object.assign(Object.create(null), {
  t1ce: 't1ce', t1c: 't1ce', t1: 't1', t1n: 't1', t2: 't2', t2w: 't2', flair: 'flair', t2f: 'flair',
  t2_blade: 't2_blade', t2_blade_cor: 't2_blade_cor',
});
const r2 = (v) => Math.round(v * 100) / 100;
const hasOwn = (o, k) => Object.prototype.hasOwnProperty.call(o, k);

function argsOf(args, allowed) {
  if (args === undefined || args === null) args = {};
  if (typeof args !== 'object' || Array.isArray(args)) throw bad('args must be an object');
  for (const k of Object.keys(args)) if (!allowed.includes(k)) throw bad('unknown argument: ' + k.slice(0, 40));
  return args;
}
function triple(v, name, integer) {
  if (!Array.isArray(v) || v.length !== 3) throw bad(name + ' must be an array of 3 numbers');
  for (const x of v) {
    if (typeof x !== 'number' || !isFinite(x)) throw bad(name + ' must contain finite numbers');
    if (integer && !Number.isInteger(x)) throw bad(name + ' must contain integers');
  }
  return v;
}
function structureArg(a) {
  if (!hasOwn(a, 'structure') || typeof a.structure !== 'string') throw bad('structure must be a string');
  return a.structure;
}

const caseCache = window.CaseCache(3);     // 디코딩한 케이스 LRU (화면에 보이는 케이스는 내보내지 않는다)
let A = null, atlasPromise = null;          // 표준 Atlas (디코딩된 사본, 모든 패널이 공유)
let V = null, vesselPromise = null;         // 표준 동맥 확률 Atlas (공유)
const viewers = {};                         // { left, right } 패널별 Viewer 인스턴스
let activeSide = 'left';                    // window.NP / window.CaseLens가 가리키는 패널
const activeViewer = () => viewers[activeSide] || viewers.left;
const shownCases = () => Object.values(viewers).map((v) => v.caseName()).filter(Boolean);   // 화면에 보이는 케이스 (LRU가 내보내지 않는다)

/* ---------- 패널별 Viewer ----------
   createViewer는 패널 하나의 상태(케이스, 카메라, 단면 커서, 표시 설정)와 렌더러를 클로저로 가진다.
   $는 이 패널의 DOM(paneRoot)과 이 패널이 쓰는 왼쪽 사이드바 사본(sideRoot) 안에서만 id를 찾는다. */
function createViewer(side, paneRoot, sideRoot) {
const ids = Object.create(null);
for (const r of [paneRoot, sideRoot]) r.querySelectorAll('[id]').forEach((e) => { ids[e.dataset.rid || e.id] = e; });
if (side !== 'left') paneRoot.querySelectorAll('[id]').forEach((e) => { e.id += '-' + side; });   // 문서 안에서 id가 겹치지 않게 한다
const $ = (id) => ids[id];
const qsa = (sel) => [...paneRoot.querySelectorAll(sel), ...sideRoot.querySelectorAll(sel)];
let C = null;                 // 현재 케이스
let paths = [];               // {name, dir:[x,y,z], origin}
let target = null, shortest = 0, lastPick = null, cursor = [0, 0, 0];
let D = BRATS_DEFAULT_META;   // 현재 케이스의 descriptor
let LIDS = [], LBY = {}, LCOL = {}, LHEX = {}, LOP = {};   // descriptor에서 만든 라벨 id 목록과 id별 이름/색/투명도
let showL = {};
let loadCount = 0;            // 진행 중인 케이스 로드 수 (0보다 크면 명령은 busy)
let lastPreset = null;        // 마지막으로 쓴 시점 이름 (사용자가 카메라를 돌리면 null)
let hlId = null;              // 강조 중인 라벨 id
let labelSig = '';            // 라벨 체크박스를 다시 만들지 판단하는 값
const atlasOn = new Set();                  // 켜 둔 구조 id
const atlasObjs = {};                       // 구조 id -> THREE.Mesh
const atlasCache = new Map();
let lutC = new Int32Array(256), lutS = new Int32Array(256);   // 라벨값 -> (구조 id + 1), 켜진 것만


/* ---------- 좌표, 마스크 ---------- */
function vox(p) {
  const [nx, ny, nz] = C.dims, [ox, oy, oz] = C.origin, [sx, sy, sz] = C.spacing;
  return [Math.round((p[0] - ox) / sx), Math.round((p[1] - oy) / sy), Math.round((p[2] - oz) / sz)];
}
function world(i, j, k) {
  return [C.origin[0] + i * C.spacing[0], C.origin[1] + j * C.spacing[1], C.origin[2] + k * C.spacing[2]];
}
function voxIndex(p) {
  const [i, j, k] = vox(p), [nx, ny, nz] = C.dims;
  if (i < 0 || j < 0 || k < 0 || i >= nx || j >= ny || k >= nz) return -1;
  return (i * ny + j) * nz + k;
}
const inBrain = (p) => { const id = voxIndex(p); return id >= 0 && C.brain[id] !== 0; };
const labelAt = (p) => { const id = voxIndex(p); return id >= 0 ? C.lab[id] : 0; };

function analyze() {
  // 라벨별 복셀 개수, 경계 점, 뇌 중심, 라벨 중심 계산을 한 번에 한다
  const [nx, ny, nz] = C.dims, lab = C.lab, brain = C.brain;
  const cnt = {}, sum = {}, bnd = {};
  for (const l of LIDS) { cnt[l] = 0; sum[l] = [0, 0, 0]; bnd[l] = []; }
  const bsum = [0, 0, 0]; let bn = 0;
  const idx = (i, j, k) => (i * ny + j) * nz + k;
  for (let i = 0; i < nx; i++) for (let j = 0; j < ny; j++) for (let k = 0; k < nz; k++) {
    const id = idx(i, j, k);
    if (brain[id]) { bsum[0] += i; bsum[1] += j; bsum[2] += k; bn++; }
    const l = lab[id];
    if (l === 0 || cnt[l] === undefined) continue;
    cnt[l]++; sum[l][0] += i; sum[l][1] += j; sum[l][2] += k;
    let edge = false;
    if (i === 0 || lab[idx(i - 1, j, k)] !== l) edge = true;
    else if (i === nx - 1 || lab[idx(i + 1, j, k)] !== l) edge = true;
    else if (j === 0 || lab[idx(i, j - 1, k)] !== l) edge = true;
    else if (j === ny - 1 || lab[idx(i, j + 1, k)] !== l) edge = true;
    else if (k === 0 || lab[idx(i, j, k - 1)] !== l) edge = true;
    else if (k === nz - 1 || lab[idx(i, j, k + 1)] !== l) edge = true;
    if (edge) bnd[l].push(i, j, k);
  }
  C.cnt = cnt; C.sum = sum;
  C.brainCenter = world(bsum[0] / bn, bsum[1] / bn, bsum[2] / bn);
  C.bnd = {};
  for (const l of LIDS) {
    const a = bnd[l], out = new Float32Array(a.length);
    for (let n = 0; n < a.length; n += 3) {
      const w = world(a[n], a[n + 1], a[n + 2]); out[n] = w[0]; out[n + 1] = w[1]; out[n + 2] = w[2];
    }
    C.bnd[l] = out;
  }
}

/* ---------- 목표점, 진입점 ---------- */
function computeTarget(mode) {
  let ls = focusIds(mode in D.focus.groups ? mode : D.focus.default);
  let n = ls.reduce((a, l) => a + C.cnt[l], 0);
  if (n === 0) { ls = LIDS.slice(); n = ls.reduce((a, l) => a + C.cnt[l], 0); }
  if (n === 0) return null;
  const c = [0, 0, 0];
  for (const l of ls) for (let a = 0; a < 3; a++) c[a] += C.sum[l][a];
  const v = [c[0] / n, c[1] / n, c[2] / n];
  const w = world(...v);
  if (ls.includes(labelAt(w))) return w;
  // 종양 밖이면 가장 가까운 선택 라벨 복셀로 옮긴다
  const [nx, ny, nz] = C.dims; let best = Infinity, bw = w;
  for (let i = 0; i < nx; i++) for (let j = 0; j < ny; j++) for (let k = 0; k < nz; k++) {
    const l = C.lab[(i * ny + j) * nz + k];
    if (l === 0 || !ls.includes(l)) continue;
    const d = (i - v[0]) ** 2 + (j - v[1]) ** 2 + (k - v[2]) ** 2;
    if (d < best) { best = d; bw = world(i, j, k); }
  }
  return bw;
}

function entryFrom(tg, dir, maxmm = 400) {
  const d = unit(dir);
  let last = null;
  for (let t = 0; t < maxmm; t += STEP) {
    const p = add(tg, mul(d, t));
    if (inBrain(p)) last = p; else if (last) return last;
  }
  return last;   // 뇌 밖으로 못 나가면 마지막 안쪽 점
}

function shortestDepth(tg) {
  let best = Infinity;
  for (const d of fib(400)) { const e = entryFrom(tg, d); if (e) best = Math.min(best, norm(sub(e, tg))); }
  return best;
}

function presetPaths() {
  const sx = target[0] >= C.brainCenter[0] ? 1 : -1, sy = target[1] >= C.brainCenter[1] ? 1 : -1;
  return [
    { name: 'A', dir: [0, 0, 1], origin: '기본: 위쪽' },
    { name: 'B', dir: [sx, 0, 0], origin: '기본: 옆쪽' },
    { name: 'C', dir: [0, sy, 0], origin: '기본: 앞/뒤쪽' },
  ];
}
function nextName() {
  const used = new Set(paths.map((p) => p.name));
  for (let c = 65; c < 91; c++) if (!used.has(String.fromCharCode(c))) return String.fromCharCode(c);
  return 'P' + paths.length;
}

/* ---------- 지표 ---------- */
function evaluate(p) {
  const entry = entryFrom(target, p.dir);
  const L = norm(sub(target, entry));
  const n = Math.max(Math.ceil(+(L / STEP).toFixed(6)), 1), ds = L / n;
  let brain = 0, first = -1;
  const per = {}, inside = {};
  for (const l of LIDS) { per[l] = 0; inside[l] = false; }
  const pts = [];
  for (let s = 0; s <= n; s++) {
    const q = add(entry, mul(sub(target, entry), s / n));
    pts.push(q);
    const id = voxIndex(q);
    if (id < 0) continue;
    if (C.brain[id]) brain++;
    const l = C.lab[id];
    if (l && per[l] !== undefined) { per[l]++; inside[l] = true; if (first < 0) first = s; }
  }
  if (first < 0) first = n;
  const res = { name: p.name, entry, length: L, brain: brain * ds, healthy: first * ds, ratio: L / shortest, labels: {} };
  for (const l of LIDS) {
    if (C.cnt[l] === 0) continue;
    let md = 0;
    if (!inside[l]) {
      md = Infinity;
      const b = C.bnd[l];
      for (let s = 0; s < pts.length; s += 2) {          // 1 mm 간격으로 샘플
        const q = pts[s];
        for (let m = 0; m < b.length; m += 3) {
          const dx = b[m] - q[0], dy = b[m + 1] - q[1], dz = b[m + 2] - q[2];
          const d = dx * dx + dy * dy + dz * dz;
          if (d < md) md = d;
        }
      }
      md = Math.sqrt(md);
    }
    res.labels[l] = { trav: per[l] * ds, min: md, hit: inside[l] };
  }
  return res;
}


/* ---------- 표준 Atlas ---------- */


function atlasIn(p, s) {
  const [nx, ny, nz] = A.dims;
  const i = Math.round(p[0] - A.origin[0]), j = Math.round(p[1] - A.origin[1]), k = Math.round(p[2] - A.origin[2]);
  if (i < 0 || j < 0 || k < 0 || i >= nx || j >= ny || k >= nz) return false;
  return (s.vol === 'c' ? A.volC : A.volS)[(i * ny + j) * nz + k] === s.val;
}

function atlasMetric(entry, sid) {
  const key = entry.map((v) => v.toFixed(1)).join(',') + '|' + target.map((v) => v.toFixed(1)).join(',') + '|' + sid;
  if (atlasCache.has(key)) return atlasCache.get(key);
  const s = A.structs[sid], L = norm(sub(target, entry)), n = Math.max(Math.ceil(+(L / STEP).toFixed(6)), 1), ds = L / n;
  let cnt = 0; const pts = [];
  for (let q = 0; q <= n; q++) {
    const p = add(entry, mul(sub(target, entry), q / n));
    if (atlasIn(p, s)) cnt++;
    if (q % 4 === 0 || q === n) pts.push(p);
  }
  const hit = cnt > 0; let md = 0;
  if (!hit) {
    md = Infinity; const b = A.bnd[sid];
    for (const q of pts) for (let m = 0; m < b.length; m += 3) {
      const dx = b[m] - q[0], dy = b[m + 1] - q[1], dz = b[m + 2] - q[2], d = dx * dx + dy * dy + dz * dz;
      if (d < md) md = d;
    }
    md = Math.sqrt(md);
  }
  const r = { trav: cnt * ds, min: md, hit };
  atlasCache.set(key, r); return r;
}

function fillAtlasResults() {
  results.forEach((r) => {
    r.atlas = {};
    if (!A) return;
    for (const sid of atlasOn) r.atlas[sid] = atlasMetric(r.entry, sid);
  });
}


async function atlasMeshFor(sid) {
  if (atlasObjs[sid]) return atlasObjs[sid];
  const raw = A.meshesRaw[String(sid)]; if (!raw) return null;
  const m = { v: f32(await unpack(raw.v)), f: u32(await unpack(raw.f)) };
  const s = A.structs[sid], op = +$('atlasOp').value / 100;
  const mesh = new THREE.Mesh(geom(m), new THREE.MeshPhongMaterial({
    color: parseInt(A.groups[s.group].color.slice(1), 16), transparent: true, opacity: op, side: THREE.DoubleSide, depthWrite: false }));
  mesh.renderOrder = 1;
  scene.add(mesh); atlasObjs[sid] = mesh; return mesh;
}

function rebuildLut() {
  lutC = new Int32Array(256); lutS = new Int32Array(256);
  if (!A) return;
  for (const sid of atlasOn) { const s = A.structs[sid]; (s.vol === 'c' ? lutC : lutS)[s.val] = sid + 1; }
}

function syncAtlasChecks() {
  const N = window.NP_ATLAS; if (!N) return;
  qsa('#atlasGroups input').forEach((el) => {
    const ids = N.structs.filter((s) => s.group === el.dataset.g).map((s) => s.id);
    const n = ids.filter((i) => atlasOn.has(i)).length;
    el.checked = n === ids.length; el.indeterminate = n > 0 && n < ids.length;
  });
  qsa('#atlasList input').forEach((el) => { el.checked = atlasOn.has(+el.dataset.s); });
}

async function setAtlasVisible(ids, on) {
  $('status').textContent = 'Atlas 불러오는 중…';
  await ensureAtlas();
  for (const sid of ids) {
    if (on) { atlasOn.add(sid); const m = await atlasMeshFor(sid); if (m) m.visible = true; }
    else { atlasOn.delete(sid); if (atlasObjs[sid]) atlasObjs[sid].visible = false; }
  }
  rebuildLut(); syncAtlasChecks();
  results.length && (fillAtlasResults(), renderTable());
  drawSlices(); updateAtlasNote();
  $('status').textContent = '3D 클릭: 단면 이동 · 드래그: 회전';
}

function updateAtlasNote() {
  const n = $('atlasNote');
  if (!A || !C) { n.textContent = ''; return; }
  if (C.align === undefined) {
    const [nx, ny, nz] = C.dims, [ax, ay, az] = A.dims; let tot = 0, inn = 0;
    const o = [Math.round(C.origin[0] - A.origin[0]), Math.round(C.origin[1] - A.origin[1]), Math.round(C.origin[2] - A.origin[2])];
    for (let i = 0; i < nx; i++) for (let j = 0; j < ny; j++) for (let k = 0; k < nz; k++) {
      const ai = i + o[0], aj = j + o[1], ak = k + o[2];
      if (ai < 0 || aj < 0 || ak < 0 || ai >= ax || aj >= ay || ak >= az) continue;
      if (A.volC[(ai * ay + aj) * az + ak] === 0) continue;
      tot++; if (C.brain[(i * ny + j) * nz + k]) inn++;
    }
    C.align = tot ? inn / tot : 0;
  }
  n.innerHTML = '대략적인 겹침 점검: Atlas 피질 복셀의 ' + (C.align * 100).toFixed(0) + '%가 이 환자의 뇌 마스크 안에 있어요. 100%에 가까울수록 크기와 위치가 비슷하다는 뜻일 뿐, 구조가 맞는다는 보장은 아니에요. 정합(registration)은 하지 않았어요.';
}

function buildAtlasUI() {
  const N = window.NP_ATLAS;
  if (!N) { $('atlasBox').innerHTML = '<div class="note">data/atlas.js 가 없어요. python -m neuropath3d.atlas 를 실행하세요.</div>'; return; }
  $('atlasN').textContent = N.structs.length + '개';
  const g = $('atlasGroups');
  for (const [key, gr] of Object.entries(N.groups)) {
    const ids = N.structs.filter((s) => s.group === key).map((s) => s.id); if (!ids.length) continue;
    const lb = document.createElement('label'); lb.className = 'chk';
    lb.innerHTML = '<input type="checkbox" data-g="' + key + '"><span class="sw" style="background:' + gr.color + '"></span> ' + gr.name + ' <span class="tag">' + ids.length + '</span>';
    lb.querySelector('input').addEventListener('change', (e) => setAtlasVisible(ids, e.target.checked));
    g.appendChild(lb);
  }
  const list = $('atlasList');
  N.structs.forEach((s) => {
    const lb = document.createElement('label'); lb.className = 'chk'; lb.dataset.q = (s.name + ' ' + s.ko).toLowerCase();
    lb.title = s.name;
    lb.innerHTML = '<input type="checkbox" data-s="' + s.id + '"><span class="sw" style="background:' + N.groups[s.group].color + '"></span>' + sName(s);
    lb.querySelector('input').addEventListener('change', (e) => setAtlasVisible([s.id], e.target.checked));
    list.appendChild(lb);
  });
  $('atlasFilter').addEventListener('input', () => {
    const q = $('atlasFilter').value.trim().toLowerCase();
    list.querySelectorAll('label').forEach((l) => { l.style.display = !q || l.dataset.q.includes(q) ? '' : 'none'; });
  });
  $('atlasOff').addEventListener('click', () => setAtlasVisible([...atlasOn], false));
  $('vAtlasSlice').addEventListener('change', drawSlices);
  $('atlasOp').addEventListener('input', () => {
    const op = +$('atlasOp').value / 100;
    Object.values(atlasObjs).forEach((m) => { m.material.opacity = op; });
    drawSlices();
  });
}


/* ---------- 표준 동맥 확률 Atlas (Mouches & Forkert 2019) ---------- */
let vOn = false, vIdx = 1, vMesh = null;
const vMeshCache = {}, vBndCache = {}, vMetricCache = new Map();

const vThr = () => V.levels[vIdx].t;

function vpAt(p) {
  const [nx, ny, nz] = V.dims;
  const i = Math.round(p[0] - V.origin[0]), j = Math.round(p[1] - V.origin[1]), k = Math.round(p[2] - V.origin[2]);
  if (i < 0 || j < 0 || k < 0 || i >= nx || j >= ny || k >= nz) return 0;
  return V.vp[(i * ny + j) * nz + k];
}

function vBoundary(t) {
  if (vBndCache[t]) return vBndCache[t];
  const [nx, ny, nz] = V.dims, vp = V.vp, out = [];
  for (let i = 0; i < nx; i++) for (let j = 0; j < ny; j++) for (let k = 0; k < nz; k++) {
    const id = (i * ny + j) * nz + k;
    if (vp[id] < t) continue;
    if (i === 0 || i === nx - 1 || j === 0 || j === ny - 1 || k === 0 || k === nz - 1 ||
        vp[id - ny * nz] < t || vp[id + ny * nz] < t || vp[id - nz] < t || vp[id + nz] < t || vp[id - 1] < t || vp[id + 1] < t)
      out.push(V.origin[0] + i, V.origin[1] + j, V.origin[2] + k);
  }
  const n = out.length / 3, stride = Math.max(1, Math.ceil(n / 6000)), s = [];
  for (let q = 0; q < n; q += stride) s.push(out[3 * q], out[3 * q + 1], out[3 * q + 2]);
  return (vBndCache[t] = Float32Array.from(s));
}

function vesselMetric(entry) {
  const t = vThr(), key = entry.map((v) => v.toFixed(1)).join(',') + '|' + target.map((v) => v.toFixed(1)).join(',') + '|' + t;
  if (vMetricCache.has(key)) return vMetricCache.get(key);
  const L = norm(sub(target, entry)), n = Math.max(Math.ceil(+(L / STEP).toFixed(6)), 1), ds = L / n;
  let cnt = 0, mx = 0; const pts = [];
  for (let q = 0; q <= n; q++) {
    const p = add(entry, mul(sub(target, entry), q / n)), v = vpAt(p);
    if (v > mx) mx = v;
    if (v >= t) cnt++;
    if (q % 4 === 0 || q === n) pts.push(p);
  }
  const hit = cnt > 0; let md = 0;
  if (!hit) {
    md = Infinity; const b = vBoundary(t);
    for (const q of pts) for (let m = 0; m < b.length; m += 3) {
      const dx = b[m] - q[0], dy = b[m + 1] - q[1], dz = b[m + 2] - q[2], d = dx * dx + dy * dy + dz * dz;
      if (d < md) md = d;
    }
    md = Math.sqrt(md);
  }
  const r = { max: mx, trav: cnt * ds, min: md, hit };
  vMetricCache.set(key, r); return r;
}

function fillVesselResults() {
  results.forEach((r) => { r.vessel = vOn && V ? vesselMetric(r.entry) : null; });
}

async function setVesselMesh() {
  if (vMesh) vMesh.visible = false;
  if (!vOn) return;
  const lv = V.levels[vIdx];
  if (!vMeshCache[lv.t]) {
    const m = { v: f32(await unpack(lv.v)), f: u32(await unpack(lv.f)) };
    const mesh = new THREE.Mesh(geom(m), new THREE.MeshPhongMaterial({
      color: 0x00e5ff, transparent: true, opacity: 0.6, side: THREE.DoubleSide, depthWrite: false }));
    mesh.renderOrder = 2; scene.add(mesh); vMeshCache[lv.t] = mesh;
  }
  vMesh = vMeshCache[lv.t]; vMesh.visible = true;
}

async function updateVessel() {
  vOn = $('vVessel').checked;
  if (vOn) { $('status').textContent = '동맥 Atlas 불러오는 중…'; await ensureVessel(); }
  vIdx = +$('vThr').value;
  if (V) $('vThrV').textContent = vThr() + '%';
  Object.values(vMeshCache).forEach((m) => { m.visible = false; });
  await setVesselMesh();
  if (results.length) { fillVesselResults(); renderTable(); }
  drawSlices();
  if (V) {
    const lv = V.levels[vIdx];
    $('vNote').textContent = '확률 ' + lv.t + '% 이상: 약 ' + lv.ml + ' mL 영역(0.5 mm 원본 기준). 경로 지표는 1 mm로 합친 값이라 약 ±2 mm 오차가 있어요. 출처: Mouches & Forkert 2019 (CC0).';
  }
  $('status').textContent = '3D 클릭: 단면 이동 · 드래그: 회전';
  syncToggles();
}

function bindVesselUI() {
  $('vVessel').addEventListener('change', updateVessel);
  $('vThr').addEventListener('input', () => { if (V) $('vThrV').textContent = V.levels[+$('vThr').value].t + '%'; });
  $('vThr').addEventListener('change', updateVessel);
  $('vVesselSlice').addEventListener('change', drawSlices);
}

/* ---------- 3D ---------- */
let renderer, scene, camera, controls, groups = {};
let rafId = 0, frameFn = null, paused = false, disposed = false, renderCalls = 0, resizeObs = null;   // 렌더 루프 제어 (보이지 않는 패널은 멈춘다)
let brainMesh = null, headMesh = null, tumorMeshes = {}, planeMeshes = [], pathGroup = null, targetMesh = null;

function init3D() {
  const view = $('view');
  renderer = new THREE.WebGLRenderer({ antialias: true });
  renderer.setPixelRatio(window.devicePixelRatio);
  view.insertBefore(renderer.domElement, view.firstChild);
  scene = new THREE.Scene(); scene.background = new THREE.Color(0x0b1020);
  camera = new THREE.PerspectiveCamera(40, 1, 1, 3000); camera.up.set(0, 0, 1);
  controls = new THREE.OrbitControls(camera, renderer.domElement);
  controls.enableDamping = true;
  controls.addEventListener('start', () => { lastPreset = null; });
  scene.add(new THREE.AmbientLight(0xffffff, 0.6));
  const dl = new THREE.DirectionalLight(0xffffff, 0.8); dl.position.set(200, -300, 400); scene.add(dl);
  const dl2 = new THREE.DirectionalLight(0xffffff, 0.4); dl2.position.set(-300, 200, -100); scene.add(dl2);
  resizeObs = new ResizeObserver(resize3D); resizeObs.observe(view);
  resize3D();
  // 클릭(드래그 아님)만 선택으로 처리한다
  let down = null;
  renderer.domElement.addEventListener('pointerdown', (e) => { down = [e.clientX, e.clientY]; });
  renderer.domElement.addEventListener('pointerup', (e) => {
    if (down && Math.hypot(e.clientX - down[0], e.clientY - down[1]) < 4 && e.button === 0) pick(e);
    down = null;
  });
  renderer.autoClear = false;
  initGizmo();
  frameFn = () => {
    rafId = requestAnimationFrame(frameFn); controls.update();
    const w = $('view').clientWidth, h = $('view').clientHeight;
    renderer.setScissorTest(false); renderer.setViewport(0, 0, w, h); renderer.clear();
    renderer.render(scene, camera); renderCalls++;
    if ($('vGizmo').checked) {
      const sz = 130;
      gizmoCam.position.copy(camera.position).sub(controls.target).normalize().multiplyScalar(4.2);
      gizmoCam.up.copy(camera.up); gizmoCam.lookAt(0, 0, 0);
      renderer.clearDepth(); renderer.setScissorTest(true);
      renderer.setViewport(w - sz - 8, 8, sz, sz); renderer.setScissor(w - sz - 8, 8, sz, sz);
      renderer.render(gizmoScene, gizmoCam);
      renderer.setScissorTest(false);
    }
  };
  rafId = requestAnimationFrame(frameFn);
}

/* 보이지 않는 패널(최대화로 가려짐)은 렌더 루프를 멈춘다. 다시 보이면 이어서 그린다 */
function pause() { if (paused || disposed) return; paused = true; cancelAnimationFrame(rafId); rafId = 0; }
function resume() { if (!paused || disposed) return; paused = false; rafId = requestAnimationFrame(frameFn); resize3D(); }
function dispose() {                  // 패널을 닫을 때 WebGL 컨텍스트까지 돌려준다
  if (disposed) return;
  pause(); disposed = true; resizeObs.disconnect();
  clearScene();
  for (const m of [...Object.values(atlasObjs), ...Object.values(vMeshCache)]) { scene.remove(m); m.geometry.dispose(); m.material.dispose(); }
  controls.dispose(); renderer.dispose(); renderer.forceContextLoss();
  renderer.domElement.remove();
}

/* 방향 표시: 카메라와 같은 방향으로 돌아가는 작은 축. R/L 빨강, A/P 초록, S/I 파랑 */
let gizmoScene, gizmoCam;
function initGizmo() {
  gizmoScene = new THREE.Scene();
  gizmoCam = new THREE.PerspectiveCamera(35, 1, 0.1, 20); gizmoCam.up.set(0, 0, 1);
  const axes = [
    { d: [1, 0, 0], c: 0xff5a5a, pos: 'R', neg: 'L' },
    { d: [0, 1, 0], c: 0x5aff7a, pos: 'A', neg: 'P' },
    { d: [0, 0, 1], c: 0x5a9bff, pos: 'S', neg: 'I' },
  ];
  const mkLabel = (t, col, p) => {
    const cv = document.createElement('canvas'); cv.width = cv.height = 64;
    const x = cv.getContext('2d'); x.font = 'bold 44px sans-serif'; x.textAlign = 'center'; x.textBaseline = 'middle';
    x.fillStyle = '#' + col.toString(16).padStart(6, '0'); x.fillText(t, 32, 34);
    const sp = new THREE.Sprite(new THREE.SpriteMaterial({ map: new THREE.CanvasTexture(cv), depthTest: false, transparent: true }));
    sp.scale.set(0.5, 0.5, 1); sp.position.set(...p); return sp;
  };
  for (const a of axes) {
    const pts = [new THREE.Vector3(...a.d.map((v) => -v * 0.8)), new THREE.Vector3(...a.d.map((v) => v * 0.8))];
    gizmoScene.add(new THREE.Line(new THREE.BufferGeometry().setFromPoints(pts), new THREE.LineBasicMaterial({ color: a.c })));
    gizmoScene.add(mkLabel(a.pos, a.c, a.d.map((v) => v * 1.12)));
    gizmoScene.add(mkLabel(a.neg, a.c, a.d.map((v) => -v * 1.12)));
    const tip = new THREE.Mesh(new THREE.SphereGeometry(0.07, 8, 8), new THREE.MeshBasicMaterial({ color: a.c }));
    tip.position.set(...a.d.map((v) => v * 0.8)); gizmoScene.add(tip);
  }
}

/* 시점 버튼. 환자 기준으로 앞은 +Y, 오른쪽은 +X, 위는 +Z */
function setView(name) {
  if (!C) return;
  const t = new THREE.Vector3(...C.brainCenter);
  const dist = name === 'home' ? 450 : Math.max(camera.position.distanceTo(controls.target), 300);
  const d = new THREE.Vector3(...VIEW_DIRS[name]).normalize().multiplyScalar(dist);
  controls.target.copy(t); camera.position.copy(t).add(d); controls.update();
  lastPreset = name;
}
function resize3D() {
  const v = $('view'), w = v.clientWidth, h = v.clientHeight;
  if (!w || !h) return;
  renderer.setSize(w, h); camera.aspect = w / h; camera.updateProjectionMatrix();
}


function clearScene() {
  for (const o of [brainMesh, headMesh, ...Object.values(tumorMeshes), ...planeMeshes, pathGroup, targetMesh]) {
    if (!o) continue; scene.remove(o);
    o.traverse && o.traverse((c) => { c.geometry && c.geometry.dispose(); if (c.material) { c.material.map && c.material.map.dispose(); c.material.dispose(); } });
  }
  brainMesh = null; headMesh = null; tumorMeshes = {}; planeMeshes = []; pathGroup = null; targetMesh = null;
}

function buildMeshes() {
  clearScene();
  if (C.meshes.brain) {
    brainMesh = new THREE.Mesh(geom(C.meshes.brain), new THREE.MeshPhongMaterial({
      color: 0xbfc5cc, transparent: true, opacity: +$('brainOp').value / 100, side: THREE.DoubleSide, depthWrite: false }));
    scene.add(brainMesh);
  }
  if (C.meshes.head) {
    headMesh = new THREE.Mesh(geom(C.meshes.head), new THREE.MeshPhongMaterial({
      color: 0xd9b8a0, transparent: true, opacity: +$('headOp').value / 100, side: THREE.DoubleSide, depthWrite: false }));
    scene.add(headMesh);
  }
  for (const l of LIDS) {
    const m = C.meshes['L' + l]; if (!m) continue;
    tumorMeshes[l] = new THREE.Mesh(geom(m), new THREE.MeshPhongMaterial({
      color: LHEX[l], transparent: LOP[l] < 1, opacity: LOP[l], side: THREE.DoubleSide, depthWrite: LOP[l] >= 0.9 }));
    scene.add(tumorMeshes[l]);
  }
  for (let a = 0; a < 3; a++) {
    const pm = new THREE.Mesh(new THREE.PlaneGeometry(130, 130),
      new THREE.MeshBasicMaterial({ color: 0xffffff, transparent: true, opacity: 0.06, side: THREE.DoubleSide, depthWrite: false }));
    if (a === 0) pm.rotation.y = Math.PI / 2;      // x 평면
    if (a === 1) pm.rotation.x = Math.PI / 2;      // y 평면
    planeMeshes.push(pm); scene.add(pm);
  }
  applyVisibility();
}


function buildPaths() {
  if (pathGroup) { scene.remove(pathGroup); pathGroup.traverse((c) => { c.geometry && c.geometry.dispose(); if (c.material) { c.material.map && c.material.map.dispose(); c.material.dispose(); } }); }
  if (targetMesh) { scene.remove(targetMesh); targetMesh.geometry.dispose(); targetMesh.material.dispose(); }
  pathGroup = new THREE.Group();
  paths.forEach((p, i) => {
    const e = entryFrom(target, p.dir); if (!e) return;
    const col = PCOL[i % PCOL.length];
    const curve = new THREE.LineCurve3(new THREE.Vector3(...e), new THREE.Vector3(...target));
    pathGroup.add(new THREE.Mesh(new THREE.TubeGeometry(curve, 2, 0.9, 8, false), new THREE.MeshBasicMaterial({ color: col })));
    const s = new THREE.Mesh(new THREE.SphereGeometry(2.3, 16, 12), new THREE.MeshBasicMaterial({ color: col }));
    s.position.set(...e); pathGroup.add(s);
    const sp = labelSprite(p.name, col);
    const out = add(e, mul(unit(sub(e, target)), 9)); sp.position.set(...out); pathGroup.add(sp);
  });
  scene.add(pathGroup);
  targetMesh = new THREE.Mesh(new THREE.SphereGeometry(1.9, 16, 12), new THREE.MeshBasicMaterial({ color: 0xffff00 }));
  targetMesh.position.set(...target); scene.add(targetMesh);
  applyVisibility();
}

function applyVisibility() {
  if (brainMesh) { brainMesh.visible = $('vBrain').checked; brainMesh.material.opacity = +$('brainOp').value / 100; }
  if (headMesh) { headMesh.visible = !!D.features.head && $('vHead').checked; headMesh.material.opacity = +$('headOp').value / 100; }
  for (const l of LIDS) if (tumorMeshes[l]) {
    const m = tumorMeshes[l], op = hlId === null ? LOP[l] : (l === hlId ? 1 : LOP[l] * 0.25);
    m.visible = !!showL[l];
    if (m.material.transparent !== (op < 1)) { m.material.transparent = op < 1; m.material.needsUpdate = true; }
    m.material.opacity = op; m.material.depthWrite = op >= 0.9;
  }
  const pathsOn = D.features.paths && $('vPaths').checked;
  if (pathGroup) pathGroup.visible = pathsOn;
  if (targetMesh) targetMesh.visible = pathsOn;
  planeMeshes.forEach((m) => { m.visible = $('vPlanes').checked; });
  placePlanes();
  syncToggles();
}
function placePlanes() { planeMeshes.forEach((m) => m.position.set(...cursor)); }

const ray = new THREE.Raycaster();
function pick(e) {
  const r = renderer.domElement.getBoundingClientRect();
  const ndc = new THREE.Vector2(((e.clientX - r.left) / r.width) * 2 - 1, -((e.clientY - r.top) / r.height) * 2 + 1);
  ray.setFromCamera(ndc, camera);
  const tum = Object.entries(tumorMeshes).filter(([l, m]) => m.visible).map(([l, m]) => m);
  let hit = tum.length ? ray.intersectObjects(tum, false)[0] : null;
  if (!hit && brainMesh && brainMesh.visible) hit = ray.intersectObject(brainMesh, false)[0];
  if (!hit) return;
  lastPick = [hit.point.x, hit.point.y, hit.point.z];
  setCursor(lastPick);
  $('status').textContent = '선택한 점 (' + lastPick.map((v) => v.toFixed(0)).join(', ') + ') mm';
}

/* ---------- 단면 ---------- */
const off = {};   // 기준 이미지 캔버스 캐시

const ZMAX = 8;
const sv = { main: 'ax', zoom: { ax: { s: 1, tx: 0, ty: 0 }, co: { s: 1, tx: 0, ty: 0 }, sa: { s: 1, tx: 0, ty: 0 } } };   // 패널별 주 단면과 단면별 확대/이동 (tx, ty는 단면 칸 크기에 대한 비율)
const clampPan = (z) => { const m = (z.s - 1) / 2; z.tx = Math.min(Math.max(z.tx, -m), m); z.ty = Math.min(Math.max(z.ty, -m), m); if (z.s <= 1) { z.s = 1; z.tx = 0; z.ty = 0; } };
function applySliceView() {
  for (const kind of Object.keys(SL)) {
    const cv = $(SL[kind].cv), z = sv.zoom[kind];
    cv.parentElement.classList.toggle('main', kind === sv.main);
    cv.style.transform = z.s > 1 ? 'translate(' + (z.tx * 100) + '%,' + (z.ty * 100) + '%) scale(' + z.s + ')' : '';
    cv.style.imageRendering = z.s > 1 ? 'pixelated' : '';
    cv.parentElement.classList.toggle('zoomed', z.s > 1);
  }
  const ms = $('mainSel'); if (ms && ms.value !== sv.main) ms.value = sv.main;
}
function resetSliceZoom() { for (const k of Object.keys(SL)) sv.zoom[k] = { s: 1, tx: 0, ty: 0 }; applySliceView(); }
function cursorVox() {
  const [nx, ny, nz] = C.dims, v = vox(cursor);
  return [Math.min(Math.max(v[0], 0), nx - 1), Math.min(Math.max(v[1], 0), ny - 1), Math.min(Math.max(v[2], 0), nz - 1)];
}

// 화면 (c, r) -> 복셀 (i, j, k)와 그 반대. 방사선과 관례: 환자 오른쪽이 화면 왼쪽.
function mapper(kind) {
  const [nx, ny, nz] = C.dims;
  if (kind === 'ax') return { W: nx, H: ny, to: (c, r, f) => [nx - 1 - c, ny - 1 - r, f[2]], from: (i, j, k) => [nx - 1 - i, ny - 1 - j] };
  if (kind === 'co') return { W: nx, H: nz, to: (c, r, f) => [nx - 1 - c, f[1], nz - 1 - r], from: (i, j, k) => [nx - 1 - i, nz - 1 - k] };
  return { W: ny, H: nz, to: (c, r, f) => [f[0], c, nz - 1 - r], from: (i, j, k) => [j, nz - 1 - k] };
}

function drawSlice(kind) {
  const spec = SL[kind], cv = $(spec.cv), M = mapper(kind), f = cursorVox();
  const [nx, ny, nz] = C.dims, vol = C.vols[$('modSel').value], lab = C.lab;
  const o = off[kind] = off[kind] || document.createElement('canvas');
  o.width = M.W; o.height = M.H;
  const x = o.getContext('2d'), img = x.createImageData(M.W, M.H), d = img.data;
  const ov = $('vOverlay').checked;
  const atlasSlice = !!A && atlasOn.size > 0 && $('vAtlasSlice').checked, aa = +$('atlasOp').value / 100 * 0.8;
  const ao = A ? [Math.round(C.origin[0] - A.origin[0]), Math.round(C.origin[1] - A.origin[1]), Math.round(C.origin[2] - A.origin[2])] : [0, 0, 0];
  const aX = A ? A.dims[0] : 0, aY = A ? A.dims[1] : 0, aZ = A ? A.dims[2] : 0;
  const vesselSlice = vOn && !!V && $('vVesselSlice').checked, vt = V ? vThr() : 0;
  const vo = V ? [Math.round(C.origin[0] - V.origin[0]), Math.round(C.origin[1] - V.origin[1]), Math.round(C.origin[2] - V.origin[2])] : [0, 0, 0];
  const vX = V ? V.dims[0] : 0, vY = V ? V.dims[1] : 0, vZ = V ? V.dims[2] : 0;
  for (let r = 0; r < M.H; r++) for (let c = 0; c < M.W; c++) {
    const [i, j, k] = M.to(c, r, f), id = (i * ny + j) * nz + k, g = vol[id], q = (r * M.W + c) * 4;
    let R = g, G = g, B = g;
    if (atlasSlice) {
      const ai = i + ao[0], aj = j + ao[1], ak = k + ao[2];
      if (ai >= 0 && aj >= 0 && ak >= 0 && ai < aX && aj < aY && ak < aZ) {
        const aid = (ai * aY + aj) * aZ + ak, sid = (lutS[A.volS[aid]] || lutC[A.volC[aid]]) - 1;
        if (sid >= 0) {
          const col = A.colors[sid];
          R = R * (1 - aa) + col[0] * aa; G = G * (1 - aa) + col[1] * aa; B = B * (1 - aa) + col[2] * aa;
        }
      }
    }
    if (vesselSlice) {
      const vi = i + vo[0], vj = j + vo[1], vk = k + vo[2];
      if (vi >= 0 && vj >= 0 && vk >= 0 && vi < vX && vj < vY && vk < vZ && V.vp[(vi * vY + vj) * vZ + vk] >= vt) {
        R = R * 0.45 + VCOL[0] * 0.55; G = G * 0.45 + VCOL[1] * 0.55; B = B * 0.45 + VCOL[2] * 0.55;
      }
    }
    const l = lab[id];
    if (ov && l && showL[l]) {
      let a = LBY[l].role === 'structure' ? 0.2 : 0.45; const col = LCOL[l];
      if (hlId !== null) a = l === hlId ? 0.8 : a * 0.3;
      R = R * (1 - a) + col[0] * a; G = G * (1 - a) + col[1] * a; B = B * (1 - a) + col[2] * a;
    }
    d[q] = R; d[q + 1] = G; d[q + 2] = B; d[q + 3] = 255;
  }
  x.putImageData(img, 0, 0);
  // 십자선과 경로가 단면을 지나는 점
  const [cx, cy] = M.from(f[0], f[1], f[2]);
  x.strokeStyle = 'rgba(255,255,0,0.55)'; x.lineWidth = 1;
  x.beginPath(); x.moveTo(cx + 0.5, 0); x.lineTo(cx + 0.5, M.H); x.moveTo(0, cy + 0.5); x.lineTo(M.W, cy + 0.5); x.stroke();
  if (D.features.paths && $('vPaths').checked) paths.forEach((p, n) => {
    const e = entryFrom(target, p.dir); if (!e) return;
    const ax = kind === 'ax' ? 2 : kind === 'co' ? 1 : 0, pl = cursor[ax];
    const a = e[ax], b = target[ax];
    if (Math.abs(b - a) < 1e-6) return;
    const t = (pl - a) / (b - a);
    if (t < 0 || t > 1) return;
    const q = add(e, mul(sub(target, e), t)), v = vox(q), m = M.from(v[0], v[1], v[2]);
    x.fillStyle = PCOL[n % PCOL.length]; x.beginPath(); x.arc(m[0] + 0.5, m[1] + 0.5, 3, 0, 7); x.fill();
  });
  cv.width = M.W; cv.height = M.H;
  cv.getContext('2d').drawImage(o, 0, 0);
  const pos = { ax: 'z', co: 'y', sa: 'x' }[kind], axi = { ax: 2, co: 1, sa: 0 }[kind];
  $(spec.cap).textContent = spec.name + '\n' + pos + '=' + cursor[axi].toFixed(0) + ' mm\n' + modLabel($('modSel').value);
  applySliceView();
}

function setCursor(p) {
  // 데이터 범위 안으로 맞춘다
  const f = vox(p), [nx, ny, nz] = C.dims;
  const i = Math.min(Math.max(f[0], 0), nx - 1), j = Math.min(Math.max(f[1], 0), ny - 1), k = Math.min(Math.max(f[2], 0), nz - 1);
  cursor = world(i, j, k);
  placePlanes(); drawSlices(); showCursorInfo();
}
function drawSlices() { for (const k of Object.keys(SL)) drawSlice(k); }
function showCursorInfo() {
  const f = cursorVox(), l = labelAt(cursor), el = $('cursorInfo');
  el.textContent = '위치 (' + cursor.map((v) => v.toFixed(0)).join(', ') + ') mm · 복셀 (' + f.join(', ') + ')';
  el.appendChild(document.createTextNode(' · ' + (l ? '라벨 ' + l + ' ' + (LBY[l] ? LBY[l].name : '') : (inBrain(cursor) ? '라벨 없음 (뇌 안)' : '뇌 밖'))));
}

function bindSliceClicks() {
  for (const kind of Object.keys(SL)) {
    const cv = $(SL[kind].cv), box = cv.parentElement;
    cv.addEventListener('contextmenu', (e) => e.preventDefault());
    cv.addEventListener('pointerdown', (e) => {
      if (e.button === 1 || e.button === 2 || e.shiftKey) {            // 가운데/오른쪽 버튼 또는 Shift+드래그: 확대한 단면 이동
        const z = sv.zoom[kind]; if (z.s <= 1) return;
        e.preventDefault(); cv.setPointerCapture(e.pointerId);
        const br = box.getBoundingClientRect();
        const move = (ev) => { z.tx += ev.movementX / br.width; z.ty += ev.movementY / br.height; clampPan(z); applySliceView(); };
        const up = () => { cv.removeEventListener('pointermove', move); cv.removeEventListener('pointerup', up); cv.removeEventListener('pointercancel', up); };
        cv.addEventListener('pointermove', move); cv.addEventListener('pointerup', up); cv.addEventListener('pointercancel', up);
        return;
      }
      if (e.button !== 0) return;
      const M = mapper(kind), r = cv.getBoundingClientRect(), s = Math.min(r.width / M.W, r.height / M.H);
      const ox = (r.width - M.W * s) / 2, oy = (r.height - M.H * s) / 2;
      const c = Math.floor((e.clientX - r.left - ox) / s), rr = Math.floor((e.clientY - r.top - oy) / s);
      if (c < 0 || rr < 0 || c >= M.W || rr >= M.H) return;
      const [i, j, k] = M.to(c, rr, cursorVox());
      const w = world(i, j, k); lastPick = w; setCursor(w);
    });
    cv.addEventListener('wheel', (e) => {                              // 휠: 포인터 위치를 기준으로 확대/축소
      e.preventDefault();
      const z = sv.zoom[kind], br = box.getBoundingClientRect(), ns = Math.min(Math.max(z.s * Math.exp(-e.deltaY * 0.0015), 1), ZMAX);
      if (ns === z.s) return;
      const ux = (e.clientX - br.left - br.width / 2) / br.width, uy = (e.clientY - br.top - br.height / 2) / br.height;
      z.tx = ux - ns * (ux - z.tx) / z.s; z.ty = uy - ns * (uy - z.ty) / z.s; z.s = ns; clampPan(z); applySliceView();
    }, { passive: false });
    cv.addEventListener('dblclick', () => { sv.zoom[kind] = { s: 1, tx: 0, ty: 0 }; applySliceView(); });
  }
  $('mainSel').addEventListener('change', () => { sv.main = $('mainSel').value in SL ? $('mainSel').value : 'ax'; applySliceView(); });
  $('zoomReset').addEventListener('click', resetSliceZoom);
}
/* ---------- 패널 ---------- */
let results = [];
let sortKey = '', sortDesc = false;   // sortKey가 빈 문자열이면 경로를 만든 순서대로 보여 준다

function metricDefs() {
  const defs = [
    { key: 'length', name: '경로 길이', get: (r) => r.length, fmt: (r) => r.length.toFixed(1) + ' mm' },
    { key: 'brain', name: '뇌 내부 통과', get: (r) => r.brain, fmt: (r) => r.brain.toFixed(1) + ' mm' },
    { key: 'healthy', name: '첫 종양 라벨 접촉 전', get: (r) => r.healthy, fmt: (r) => r.healthy.toFixed(1) + ' mm' },
    { key: 'ratio', name: '최단 직선 대비', get: (r) => r.ratio, fmt: (r) => r.ratio.toFixed(2) + '배' },
  ];
  for (const l of LIDS) {
    if (C.cnt[l] === 0) continue;
    defs.push({ key: 'trav' + l, name: '라벨 ' + l + ' 통과', get: (r) => r.labels[l].trav, fmt: (r) => r.labels[l].trav.toFixed(1) + ' mm' });
    defs.push({ key: 'min' + l, name: '라벨 ' + l + ' 최소거리', get: (r) => (r.labels[l].hit ? 0 : r.labels[l].min),
      fmt: (r) => (r.labels[l].hit ? '겹침' : r.labels[l].min.toFixed(1) + ' mm') });
  }
  if (A) for (const sid of atlasOn) {
    const s = A.structs[sid];
    defs.push({ key: 'atlas' + sid, atlas: true, name: sName(s), title: s.name,
      get: (r) => (r.atlas[sid].hit ? 0 : r.atlas[sid].min),
      fmt: (r) => (r.atlas[sid].hit ? '겹침 ' + r.atlas[sid].trav.toFixed(1) + ' mm' : r.atlas[sid].min.toFixed(1) + ' mm') });
  }
  if (vOn && V && results.length && results[0].vessel) {
    const t = vThr();
    defs.push({ key: 'vmax', vessel: true, name: '경로상 최대 동맥 확률', get: (r) => r.vessel.max, fmt: (r) => r.vessel.max + '%' });
    defs.push({ key: 'vtrav', vessel: true, name: '확률 ≥' + t + '% 영역 통과', get: (r) => r.vessel.trav, fmt: (r) => r.vessel.trav.toFixed(1) + ' mm' });
    defs.push({ key: 'vmin', vessel: true, name: '확률 ≥' + t + '% 영역 최소거리', get: (r) => (r.vessel.hit ? 0 : r.vessel.min),
      fmt: (r) => (r.vessel.hit ? '겹침' : (isFinite(r.vessel.min) ? r.vessel.min.toFixed(1) + ' mm' : '-')) });
  }
  return defs;
}

function renderTable() {
  const defs = metricDefs();
  let order = results.map((_, i) => i);
  const d = defs.find((x) => x.key === sortKey);
  if (d) order.sort((a, b) => (d.get(results[a]) - d.get(results[b])) * (sortDesc ? -1 : 1) || a - b);
  const arrow = (k) => (k === sortKey ? (sortDesc ? ' ▼' : ' ▲') : '');
  const head = '<tr><th>지표 <span class="tag">(행 이름 클릭 = 정렬)</span></th>' + order.map((i) =>
    '<th style="color:' + PCOL[i % PCOL.length] + '">' + results[i].name + '</th>').join('') + '</tr>';
  let curSec = '';
  const SEC = { atlas: '표준 Atlas (참고용, 이 환자의 구조 아님). 겹치면 통과 길이, 아니면 최소거리',
    vessel: '표준 동맥 확률 Atlas (참고용, 이 환자의 혈관 아님)' };
  const body = defs.map((m) => {
    let pre = '';
    const sec = m.atlas ? 'atlas' : m.vessel ? 'vessel' : '';
    if (sec && sec !== curSec) { curSec = sec; pre = '<tr><td colspan="' + (order.length + 1) + '" style="color:#7fb2ff;text-align:left;padding-top:8px">' + SEC[sec] + '</td></tr>'; }
    return pre + '<tr><td class="sortable" data-k="' + m.key + '"' + (m.title ? ' title="' + m.title + '"' : '') + ' style="cursor:pointer' + (m.key === sortKey ? ';color:#9fc3e6' : '') + '">' +
      m.name + arrow(m.key) + '</td>' + order.map((i) => '<td>' + m.fmt(results[i]) + '</td>').join('') + '</tr>';
  }).join('');
  $('metrics').innerHTML = '<table>' + head + body + '</table>' +
    '<div class="note">출처: 환자 데이터(' + esc(D.title) + ' 분할 마스크). 최소거리는 경계 복셀 기준 근사값(라벨 약 ±1 mm, Atlas 약 ±2 mm)이에요. 최단 직선은 목표점에서 400방향을 샘플해 구했고 ' +
    shortest.toFixed(1) + ' mm였어요. 추천 경로가 아니에요. 정렬은 순서만 바꿀 뿐 좋고 나쁨을 뜻하지 않아요.</div>';
  $('metrics').querySelectorAll('.sortable').forEach((el) => el.addEventListener('click', () => setSort(el.dataset.k)));
  const sel = $('sortSel'), keep = sortKey;
  sel.innerHTML = '<option value="">만든 순서</option>' + defs.map((m) => '<option value="' + m.key + '">' + m.name + '</option>').join('');
  sel.value = defs.some((m) => m.key === keep) ? keep : '';
  $('sortDir').textContent = sortDesc ? '내림차순 ▼' : '오름차순 ▲';
}

function setSort(key) {
  if (key === sortKey && key) sortDesc = !sortDesc; else { sortKey = key; sortDesc = false; }
  renderTable();
}

function refreshAnalysis() {
  shortest = shortestDepth(target);
  results = paths.map(evaluate);
  fillAtlasResults();
  fillVesselResults();
  buildPaths();
  renderTable();
  $('pathList').innerHTML = paths.length ? paths.map((p, i) =>
    '<div class="prow"><span style="color:' + PCOL[i % PCOL.length] + '">● ' + p.name + '</span> <span class="tag">' + p.origin +
    '</span><button class="del" data-i="' + i + '">삭제</button></div>').join('') +
    '<button id="delAll">모두 삭제</button>' : '<div class="note">경로가 없어요. 왼쪽에서 추가하세요.</div>';
  $('pathList').querySelectorAll('.del').forEach((el) => el.addEventListener('click', () => {
    paths.splice(+el.dataset.i, 1); refreshAnalysis();
  }));
  const da = $('delAll'); if (da) da.addEventListener('click', () => { paths = []; refreshAnalysis(); });
  drawSlices();
}

function showTumorInfo() {
  const tb = document.createElement('table');
  const row = (cells, tag) => {
    const tr = document.createElement('tr');
    cells.forEach((t) => { const c = document.createElement(tag); c.textContent = t; tr.appendChild(c); });
    tb.appendChild(tr);
  };
  row(['구조', '부피', '표면적'], 'th');
  for (const l of LIDS) {
    const s = C.stats[l], nm = '라벨 ' + l + ' ' + LBY[l].name;
    if (!s || !s.volume_ml) row([nm, '없음', ''], 'td');
    else row([nm, s.volume_ml + ' mL', (s.surface_mm2 / 100).toFixed(0) + ' cm²'], 'td');
  }
  $('tumorInfo').replaceChildren(tb);
  $('caseNote').textContent = '케이스 ' + C.name + '. ' + (D.notes || []).join(' ') + ' 부피와 표면적은 평활화 전 메시 기준이에요.';
}

/* ---------- descriptor 적용 ---------- */
function focusIds(group) {
  const keys = D.focus.groups[group] || [];
  return D.labels.filter((lb) => keys.includes(lb.key)).map((lb) => lb.id);
}
function modLabel(key) {
  const m = D.modalities.find((x) => x.key === key);
  return m ? m.label : key;
}
function applyDescriptor(meta) {
  const prevMod = D.modalities.find((m) => m.key === $('modSel').value);
  const prevTgt = $('tgtSel').value;
  D = meta;
  LIDS = D.labels.map((lb) => lb.id); LBY = {}; LCOL = {}; LHEX = {}; LOP = {};
  for (const lb of D.labels) { LBY[lb.id] = lb; LCOL[lb.id] = hexRgb(lb.color); LHEX[lb.id] = hexNum(lb.color); LOP[lb.id] = lb.opacity; }
  // 라벨 체크박스: 라벨 구성이 바뀔 때만 다시 만든다(같은 데이터셋끼리는 켜고 끈 상태 유지)
  const sig = JSON.stringify(D.labels);
  if (sig !== labelSig) {
    labelSig = sig; showL = {};
    const box = $('labelBox'); box.replaceChildren();
    for (const lb of D.labels) {
      showL[lb.id] = true;
      const lab = document.createElement('label'); lab.className = 'chk';
      const cb = document.createElement('input'); cb.type = 'checkbox'; cb.id = 'vL' + lb.id; ids[cb.id] = cb; cb.checked = true;
      cb.addEventListener('change', () => { showL[lb.id] = cb.checked; applyVisibility(); drawSlices(); });
      const sw = document.createElement('span'); sw.className = 'sw'; sw.style.background = lb.color;
      lab.append(cb, sw, document.createTextNode(' ' + lb.id + ' ' + lb.name));
      box.appendChild(lab);
    }
  }
  // 모달리티: 같은 canonical이 있으면 유지, 없으면 기본값
  const ms = $('modSel'); ms.replaceChildren();
  for (const m of D.modalities) {
    const o = document.createElement('option'); o.value = m.key; o.dataset.canonical = m.canonical;
    o.textContent = m.label + (m.note ? ' (' + m.note + ')' : ''); ms.appendChild(o);
  }
  const keep = prevMod && D.modalities.find((m) => m.canonical === prevMod.canonical);
  ms.value = (keep || D.modalities.find((m) => m.canonical === D.default_modality) || D.modalities[0]).key;
  // 목표점 선택: focus 그룹
  const ts = $('tgtSel'); ts.replaceChildren();
  for (const g of Object.keys(D.focus.groups)) {
    const ids = focusIds(g), o = document.createElement('option'); o.value = g;
    o.textContent = g === 'all' ? '전체 라벨의 중심' : '라벨 ' + ids.join('+') + ' (' + ids.map((l) => LBY[l].name).join('+') + ')의 중심';
    ts.appendChild(o);
  }
  ts.value = prevTgt in D.focus.groups ? prevTgt : D.focus.default;
  // 기능 패널: descriptor에서 끈 기능은 숨긴다
  qsa('[data-feature]').forEach((el) => { el.style.display = D.features[el.dataset.feature] ? '' : 'none'; });
  if (!D.features.atlas && atlasOn.size) { for (const sid of atlasOn) if (atlasObjs[sid]) atlasObjs[sid].visible = false; atlasOn.clear(); rebuildLut(); syncAtlasChecks(); }
  if (!D.features.vessel && vOn) { $('vVessel').checked = false; vOn = false; Object.values(vMeshCache).forEach((m) => { m.visible = false; }); }
  const sb = $('sibBox'), sibs = D.siblings || [];
  sb.replaceChildren();
  if (sibs.length > 1) {
    const idx = window.NP_CASE_INDEX || {};
    for (const sid of sibs) {
      const b = document.createElement('button'); b.dataset.sib = sid; b.textContent = tpLabel(idx[sid] && idx[sid].timepoint) || sid;
      if (sid === D.case_id) b.disabled = true;
      b.addEventListener('click', () => { $('caseSel').value = sid; openCase(sid); });
      sb.appendChild(b);
    }
    sb.style.display = '';
  } else sb.style.display = 'none';
  $('srcCase').textContent = D.title + ' 구조 MRI + 분할 마스크';
  const tp = D.timepoint || ((window.NP_CASE_INDEX || {})[D.case_id] || {}).timepoint || null, bd = $('caseBadge');
  bd.textContent = tp ? tpLabel(tp) : 'BraTS 테스트용';
  bd.className = 'badge ' + (tp === 'intra' ? 'intra' : tp ? '' : 'plain');
  const vb = $('ventBtn'), hasVent = D.labels.some((lb) => lb.key === 'ventricles');
  vb.disabled = !hasVent; vb.title = hasVent ? '뇌실 분할 표시' : '이 증례에는 뇌실 분할이 없어요';
  const third = $('thirdBtn');
  if (D.features.vessel) { third.textContent = '혈관'; third.title = '표준 동맥 확률 Atlas (이 환자의 혈관이 아님)'; third.disabled = false; }
  else if (D.features.head) { third.textContent = '두피/두개골'; third.title = '영상 밝기 임계값으로 만든 두피/두개골 표면'; third.disabled = false; }
  else { third.textContent = '두피/두개골'; third.title = '이 증례에는 없어요'; third.disabled = true; }
  $('secAdv').style.display = ((D.features.atlas || D.features.vessel || D.features.paths) && /[?&]adv=1/.test(location.search)) ? '' : 'none'; // 고급 도구는 ?adv=1일 때만 표시
  const nb = $('noteBanner'); nb.textContent = (D.notes || []).join(' '); nb.style.display = (D.notes || []).length ? '' : 'none';
}


/* ---------- 3D 표시 전환, 조작 모드, 환자 정보 ---------- */
function syncToggles() {
  const on = { brain: $('vBrain').checked || D.labels.some((lb) => lb.key === 'cerebrum' && showL[lb.id]), third: D.features.vessel ? $('vVessel').checked : (!!D.features.head && $('vHead').checked),
    tumor: D.labels.some((lb) => lb.role !== 'structure' && showL[lb.id]),
    vent: D.labels.some((lb) => lb.key === 'ventricles' && showL[lb.id]) };
  qsa('.seg3 button').forEach((b) => b.classList.toggle('on', !!on[b.dataset.t]));
}
function bindViewUI() {
  // '뇌' 버튼은 뇌 표면과 대뇌(cerebrum) 구조 메시를 함께 켜고 끈다. 뇌실은 내부 구조라 그대로 둔다.
  const cerebra = () => D.labels.filter((lb) => lb.key === 'cerebrum');
  const seg = { brain() {
      const turnOn = !($('vBrain').checked || cerebra().some((lb) => showL[lb.id]));
      $('vBrain').checked = turnOn;
      for (const lb of cerebra()) { showL[lb.id] = turnOn; $('vL' + lb.id).checked = turnOn; if (!turnOn && hlId === lb.id) hlId = null; }
      applyVisibility(); drawSlices();
    },
    third() {
      if (D.features.vessel) { $('vVessel').checked = !$('vVessel').checked; updateVessel(); }
      else if (D.features.head) { $('vHead').checked = !$('vHead').checked; applyVisibility(); drawSlices(); }
    },
    vent() {
      const vs = D.labels.filter((lb) => lb.key === 'ventricles'); if (!vs.length) return;
      const turnOn = !vs.some((lb) => showL[lb.id]);
      for (const lb of vs) { showL[lb.id] = turnOn; $('vL' + lb.id).checked = turnOn; if (!turnOn && hlId === lb.id) hlId = null; }
      applyVisibility(); drawSlices();
    },
    tumor() {
      const ls = D.labels.filter((lb) => lb.role !== 'structure'), turnOn = !ls.some((lb) => showL[lb.id]);
      for (const lb of ls) { showL[lb.id] = turnOn; $('vL' + lb.id).checked = turnOn; if (!turnOn && hlId === lb.id) hlId = null; }
      applyVisibility(); drawSlices();
    } };
  qsa('.seg3 button').forEach((b) => b.addEventListener('click', () => { if (C) seg[b.dataset.t](); }));
  const MB = { rotate: THREE.MOUSE.ROTATE, pan: THREE.MOUSE.PAN, zoom: THREE.MOUSE.DOLLY };
  qsa('.p-toolbar button').forEach((b) => b.addEventListener('click', async () => {
    const m = b.dataset.mode;
    if (m === 'reset') {
      await window.CaseLens.execute({ id: 'ui-reset', name: 'reset_view' });
      $('status').textContent = '3D 클릭: 단면 이동 · 드래그: 회전'; return;
    }
    controls.mouseButtons.LEFT = MB[m];
    qsa('.p-toolbar button[data-mode]').forEach((x) => x.classList.toggle('on', x === b));
  }));
  $('fsBtn').addEventListener('click', () => {
    if (document.fullscreenElement) document.exitFullscreen(); else if ($('view').requestFullscreen) $('view').requestFullscreen().catch(() => {});
  });
  $('sliceToggle').addEventListener('click', () => {
    const c = $('slicesCard').classList.toggle('collapsed'); $('sliceToggle').textContent = c ? '▸' : '▾';
  });
}

// 환자 정보: 백엔드가 임상 표(ReMIND XLSX)에서 읽어 준다. 백엔드가 없으면 표시하지 않는다.
async function showPatient() {
  const dl = $('patientInfo'), note = $('patientNote'), name = C.name;
  const fill = (rows, msg) => {
    if (!C || C.name !== name) return;
    dl.className = rows.length ? 'kv' : 'kv one'; dl.replaceChildren();
    if (!rows.length) dl.textContent = msg;
    for (const [k, v] of rows) {
      const dt = document.createElement('dt'), dd = document.createElement('dd');
      dt.textContent = k; dd.textContent = v; dl.append(dt, dd);
    }
    const psum = paneRoot.querySelector('.psum');       // 패널 머리글의 한 줄 요약 (진단 · 병기)
    if (psum) psum.textContent = rows.filter(([k]) => k === '진단' || k === '병기').map(([, v]) => v).join(' · ');
    note.textContent = rows.length ? (D.dataset === 'remind' ? '출처: ReMIND 임상 데이터 표 (사례 사실표). 임상 기록이 아니에요.' : '') : '';
  };
  const seg = [];
  const tum = D.labels.filter((lb) => lb.role === 'tumor');
  const ml = tum.reduce((a, lb) => a + ((C.stats[lb.id] && C.stats[lb.id].volume_ml) || 0), 0);
  if (ml > 0) seg.push([tum.map((lb) => lb.name).join('+') + ' 부피', (Math.round(ml * 10) / 10) + ' mL (영상 분할)']);
  if (D.dataset !== 'remind') { fill([], '정보 없음 (BraTS 테스트용)'); note.textContent = 'BraTS 공개 데이터에는 환자의 나이, 성별, 진단 정보가 없어요.'; return; }
  fill(seg, '불러오는 중…');
  if (!(await backendP)) { fill(seg, '백엔드가 연결되면 임상 표의 값이 표시돼요 (python -m caselens_server)'); return; }
  try {
    const r = await fetch('/api/patient/' + encodeURIComponent(D.patient_id || ((window.NP_CASE_INDEX || {})[name] || {}).patient_id || ''));
    if (!r.ok) throw new Error('HTTP ' + r.status);
    const p = await r.json(), rows = [];
    const sex = { Male: '남', Female: '여' }[p.sex] || p.sex;
    if (p.sex || p.age !== null) rows.push(['성별 / 나이', [sex, p.age !== null && p.age !== undefined ? p.age + '세' : null].filter(Boolean).join(' / ')]);
    if (p.diagnosis) rows.push(['진단', p.diagnosis]);
    if (p.who_grade) rows.push(['병기', 'WHO grade ' + p.who_grade]);
    if (p.tumor_location) rows.push(['종양 위치', p.tumor_location]);
    if (p.preop_volume_ml !== null && p.preop_volume_ml !== undefined) rows.push(['수술 전 부피 (표)', p.preop_volume_ml + ' mL']);
    fill(rows.concat(seg), '정보 없음');
  } catch (e) { fill(seg, '환자 정보를 불러오지 못했어요'); }
}

function drawThumb() {
  const t = $('caseThumb'), x = t.getContext('2d'), src = $('cAx');
  x.fillStyle = '#000'; x.fillRect(0, 0, t.width, t.height);
  if (!src.width || !src.height) return;
  const s = Math.min(t.width / src.width, t.height / src.height), w = src.width * s, h = src.height * s;
  x.drawImage(src, (t.width - w) / 2, (t.height - h) / 2, w, h);
}

/* ---------- 케이스 로드 ---------- */
async function openCase(name) {
  loadCount++;
  $('loading').style.display = 'flex'; $('loading').textContent = name + ' 불러오는 중…';
  try {
    const hit = caseCache.get(name);
    const next = hit || await fetchCase(name);
    caseCache.put(name, next, shownCases());
    C = next;
    hlId = null; lastPreset = null;
    $('caseSel').value = name;
    applyDescriptor(C.meta);
    analyze();
    target = computeTarget($('tgtSel').value);
    if (!target && D.features.paths) throw new Error('종양 마스크가 비어 있어요');
    paths = D.features.paths ? presetPaths() : [];
    cursor = (target || C.brainCenter).slice(); lastPick = null; resetSliceZoom();
    buildMeshes();
    if (D.features.paths) refreshAnalysis(); else { results = []; drawSlices(); }
    showTumorInfo(); showCursorInfo(); updateAtlasNote(); drawThumb(); showPatient();
    camera.position.set(C.brainCenter[0] + 170, C.brainCenter[1] - 225, C.brainCenter[2] + 135);
    controls.target.set(...C.brainCenter); controls.update();
    $('status').textContent = '3D 클릭: 단면 이동 · 드래그: 회전';
    if (side === 'left') history.replaceState(null, '', '?case=' + encodeURIComponent(name));
  } catch (err) {
    console.error(err); $('loading').textContent = '오류: ' + err.message;
    setTimeout(() => { $('loading').style.display = 'none'; }, 3000);
    loadCount--; return false;
  }
  $('loading').style.display = 'none';
  loadCount--;
  window.dispatchEvent(new CustomEvent('caselens:case', { detail: { case_id: name, side } }));   // workspace.js가 탭 제목을 맞춘다
  return true;
}
/* ---------- 탭 전환용 스냅샷 (JSON으로 직렬화 가능, 디코딩된 볼륨은 담지 않는다) ---------- */
function snapshot() {
  if (!C) return null;
  const labels = {};
  for (const lb of D.labels) labels[lb.key] = !!showL[lb.id];
  const hl = hlId !== null ? LBY[hlId] : null;
  return { case_id: C.name, modality: $('modSel').value,
    brain: { on: $('vBrain').checked, op: +$('brainOp').value }, head: { on: $('vHead').checked, op: +$('headOp').value },
    labels, highlight: hl ? hl.key : null, overlay: $('vOverlay').checked, gizmo: $('vGizmo').checked,
    cursor: cursor.slice(), slice: { main: sv.main, zoom: JSON.parse(JSON.stringify(sv.zoom)) }, camera: { preset: lastPreset, position: camera.position.toArray(), target: controls.target.toArray() } };
}
const finite3 = (v) => Array.isArray(v) && v.length === 3 && v.every((x) => typeof x === 'number' && isFinite(x));
async function restore(s) {
  if (!s || typeof s !== 'object' || typeof s.case_id !== 'string' || !(window.NP_CASES || []).includes(s.case_id)) return false;
  if (!C || C.name !== s.case_id) { if (!(await openCase(s.case_id))) return false; }
  if (typeof s.modality === 'string' && D.modalities.some((m) => m.key === s.modality)) $('modSel').value = s.modality;
  const op = (v, el) => (typeof v === 'number' && isFinite(v) ? String(Math.min(Math.max(Math.round(v), +$(el).min), +$(el).max)) : null);
  if (s.brain) { if (typeof s.brain.on === 'boolean') $('vBrain').checked = s.brain.on; const o = op(s.brain.op, 'brainOp'); if (o !== null) $('brainOp').value = o; }
  if (s.head) { if (typeof s.head.on === 'boolean') $('vHead').checked = s.head.on; const o = op(s.head.op, 'headOp'); if (o !== null) $('headOp').value = o; }
  if (s.labels && typeof s.labels === 'object') for (const lb of D.labels) if (typeof s.labels[lb.key] === 'boolean') { showL[lb.id] = s.labels[lb.key]; $('vL' + lb.id).checked = showL[lb.id]; }
  const hl = typeof s.highlight === 'string' ? labelByKey(s.highlight) : null;
  hlId = hl && C.cnt[hl.id] ? hl.id : null;
  if (typeof s.overlay === 'boolean') $('vOverlay').checked = s.overlay;
  if (typeof s.gizmo === 'boolean') $('vGizmo').checked = s.gizmo;
  if (s.camera && finite3(s.camera.position) && finite3(s.camera.target)) {
    camera.position.set(...s.camera.position); controls.target.set(...s.camera.target); controls.update();
    lastPreset = typeof s.camera.preset === 'string' && hasOwn(VIEW_DIRS, s.camera.preset) ? s.camera.preset : null;
  }
  if (s.slice && typeof s.slice === 'object') {
    if (hasOwn(SL, s.slice.main)) sv.main = s.slice.main;
    for (const k of Object.keys(SL)) {
      const z = s.slice.zoom && s.slice.zoom[k];
      sv.zoom[k] = z && [z.s, z.tx, z.ty].every((x) => typeof x === 'number' && isFinite(x)) ? { s: Math.min(Math.max(z.s, 1), ZMAX), tx: z.tx, ty: z.ty } : { s: 1, tx: 0, ty: 0 };
      clampPan(sv.zoom[k]);
    }
  } else if (s.slice === undefined) resetSliceZoom();
  applySliceView();
  applyVisibility();
  const v = finite3(s.cursor) ? vox(s.cursor) : null;
  if (v && v.every((x, a) => x >= 0 && x < C.dims[a])) { cursor = s.cursor.slice(); placePlanes(); drawSlices(); showCursorInfo(); }   // 저장한 커서를 그대로 쓴다 (격자에 다시 맞추지 않음)
  else if (v) setCursor(s.cursor); else drawSlices();
  return true;
}
function releaseCase(name) {          // 닫은 탭의 디코딩 사본을 버린다 (화면에 보이는 케이스는 버리지 않는다)
  if (C && C.name === name) return false;
  return caseCache.delete(name);
}

function onTargetChange() {
  target = computeTarget($('tgtSel').value);
  if (!target) return;
  cursor = target.slice();
  if (D.features.paths) refreshAnalysis();
  setCursor(cursor);
}

function addPath(dir, origin) {
  paths.push({ name: nextName(), dir, origin });
  refreshAnalysis();
}

function bindUI() {
  const cs = $('caseSel');
  const index = window.NP_CASE_INDEX || {};
  // BraTS는 뷰어 회귀 테스트용이라 기본 목록에서는 숨긴다 (?adv=1 이거나 주소로 직접 열 때만 표시)
  const qs = new URLSearchParams(location.search), showBraTS = qs.get('adv') === '1' || /^BraTS/.test(qs.get('case') || '');
  (window.NP_CASES || []).filter((n) => showBraTS || !/^BraTS/.test(n)).forEach((n) => {
    const o = document.createElement('option'); o.value = n;
    o.textContent = n; cs.appendChild(o);
  });
  cs.addEventListener('change', () => openCase(cs.value));
  $('modSel').addEventListener('change', drawSlices);
  ['vBrain', 'vHead', 'headOp', 'vPaths', 'vPlanes', 'brainOp'].forEach((id) => $(id).addEventListener('input', () => { applyVisibility(); drawSlices(); }));
  $('vOverlay').addEventListener('change', drawSlices);
  $('tgtSel').addEventListener('change', onTargetChange);
  $('sortSel').addEventListener('change', () => { sortKey = $('sortSel').value; sortDesc = false; renderTable(); });
  $('sortDir').addEventListener('click', () => { sortDesc = !sortDesc; renderTable(); });
  $('az').addEventListener('input', () => { $('azv').textContent = $('az').value + '°'; });
  $('el').addEventListener('input', () => { $('elv').textContent = $('el').value + '°'; });
  $('addAng').addEventListener('click', () => addPath(dirFromAngles(+$('az').value, +$('el').value), '각도 ' + $('az').value + '°/' + $('el').value + '°'));
  $('addPick').addEventListener('click', () => {
    if (!lastPick) { $('status').textContent = '먼저 3D 화면이나 단면을 클릭하세요'; return; }
    const d = sub(lastPick, target); if (norm(d) < 1e-6) return;
    addPath(unit(d), '클릭 점 방향');
  });
  bindSliceClicks(); bindViewUI();
  qsa('.p-viewBtns button').forEach((b) => b.addEventListener('click', () => setView(b.dataset.v)));
}

const labelByKey = (key) => D.labels.find((lb) => lb.key === key) || null;
const headPresent = () => !!headMesh && !!D.features.head;

function setStructureVisible(key, on) {
  if (key === 'brain') {
    if (!brainMesh) throw unav('this case has no brain surface');
    $('vBrain').checked = on;
  } else if (key === 'head') {
    if (!headPresent()) throw unav('this case has no scalp/skull surface');
    $('vHead').checked = on;
  } else {
    const lb = labelByKey(key);
    if (!lb) throw bad('unknown structure for this case');
    $('vL' + lb.id).checked = on; showL[lb.id] = on;
    if (!on && hlId === lb.id) hlId = null;
  }
  applyVisibility(); drawSlices();
}

function setBrainOpacity(v) {
  $('brainOp').value = String(Math.round(v * 100));
  applyVisibility(); drawSlices();
}

function focusTumor(mode) {
  const w = computeTarget(mode);
  if (!w) throw unav('no segmentation voxels to focus on');
  let ls = focusIds(mode).filter((l) => C.cnt[l] > 0);
  if (!ls.length) ls = LIDS.filter((l) => C.cnt[l] > 0);
  const lo = [Infinity, Infinity, Infinity], hi = [-Infinity, -Infinity, -Infinity];
  for (const l of ls) {
    const b = C.bnd[l];
    for (let m = 0; m < b.length; m += 3) for (let a = 0; a < 3; a++) { lo[a] = Math.min(lo[a], b[m + a]); hi[a] = Math.max(hi[a], b[m + a]); }
  }
  const radius = isFinite(lo[0]) ? Math.hypot(hi[0] - lo[0], hi[1] - lo[1], hi[2] - lo[2]) / 2 : 40;
  const dist = Math.min(Math.max(radius * 3.2, 100), 450);
  const t = new THREE.Vector3(...w);
  const dir = camera.position.clone().sub(controls.target);
  if (dir.length() < 1e-6) dir.set(...VIEW_DIRS.home);
  dir.normalize().multiplyScalar(dist);
  controls.target.copy(t); camera.position.copy(t).add(dir); controls.update();
  lastPreset = null;
  setCursor(w);
}

function resetView() {
  hlId = null;
  for (const lb of D.labels) { showL[lb.id] = true; $('vL' + lb.id).checked = true; }
  $('vBrain').checked = DEFAULT_STATE.brainVisible; $('brainOp').value = String(Math.round(DEFAULT_STATE.brainOpacity * 100));
  $('vHead').checked = DEFAULT_STATE.headVisible; $('headOp').value = String(Math.round(DEFAULT_STATE.headOpacity * 100));
  $('vOverlay').checked = true;
  const m = D.modalities.find((x) => x.canonical === D.default_modality) || D.modalities[0];
  $('modSel').value = m.key;
  setView(DEFAULT_STATE.preset);
  applyVisibility();
  setCursor((target || C.brainCenter).slice());     // setCursor가 단면을 다시 그린다
}

const HANDLERS = Object.assign(Object.create(null), {
  focus_tumor(args) {
    const a = argsOf(args, ['mode']);
    let mode = D.focus.default;
    if (hasOwn(a, 'mode')) {
      if (typeof a.mode !== 'string' || !hasOwn(D.focus.groups, a.mode)) throw bad('mode must be one of: ' + Object.keys(D.focus.groups).join(', '));
      mode = a.mode;
    }
    focusTumor(mode);
  },
  set_camera_view(args) {
    const a = argsOf(args, ['view']);
    if (typeof a.view !== 'string' || !hasOwn(VIEW_DIRS, a.view)) throw bad('view must be one of: ' + Object.keys(VIEW_DIRS).join(', '));
    setView(a.view);
  },
  set_modality(args) {
    const a = argsOf(args, ['modality']);
    if (typeof a.modality !== 'string') throw bad('modality must be a string');
    const q = a.modality.toLowerCase(), canon = MOD_ALIAS[q] || q;
    const m = D.modalities.find((x) => x.canonical === canon || x.key === q);
    if (!m) {
      if (Object.values(MOD_ALIAS).includes(canon)) throw unav('modality not available in this case: ' + canon);
      throw bad('unknown modality');
    }
    $('modSel').value = m.key; drawSlices();
  },
  set_slice_position(args) {
    const a = argsOf(args, ['mm', 'vox']);
    if (hasOwn(a, 'mm') === hasOwn(a, 'vox')) throw bad('give exactly one of mm or vox');
    const [nx, ny, nz] = C.dims;
    const v = hasOwn(a, 'mm') ? vox(triple(a.mm, 'mm', false)) : triple(a.vox, 'vox', true);
    if (v[0] < 0 || v[1] < 0 || v[2] < 0 || v[0] >= nx || v[1] >= ny || v[2] >= nz) throw oor('position is outside the volume (dims ' + C.dims.join('x') + ')');
    setCursor(world(v[0], v[1], v[2]));
  },
  highlight_segmentation(args) {
    const a = argsOf(args, ['structure']);
    const key = structureArg(a), lb = labelByKey(key);
    if (!lb) throw bad('structure must be one of: ' + D.labels.map((x) => x.key).join(', '));
    if (!C.cnt[lb.id]) throw unav('this structure has no voxels in this case');
    $('vL' + lb.id).checked = true; showL[lb.id] = true; hlId = lb.id;
    applyVisibility(); drawSlices();
  },
  set_brain_opacity(args) {
    const a = argsOf(args, ['value']);
    if (typeof a.value !== 'number' || !isFinite(a.value)) throw bad('value must be a finite number');
    if (a.value < OPACITY_MIN - 1e-9 || a.value > OPACITY_MAX + 1e-9) throw oor('value must be between ' + OPACITY_MIN + ' and ' + OPACITY_MAX);
    setBrainOpacity(a.value);
  },
  show_structure(args) { setStructureVisible(structureArg(argsOf(args, ['structure'])), true); },
  hide_structure(args) { setStructureVisible(structureArg(argsOf(args, ['structure'])), false); },
  reset_view(args) { argsOf(args, []); resetView(); },
});

/* 내부 명령: 에이전트 허용 목록에는 없고, 백엔드가 /api/viewer/load_case로만 연다 */
const INTERNAL = Object.assign(Object.create(null), {
  async load_case(args) {
    const a = argsOf(args, ['case_id']);
    if (typeof a.case_id !== 'string' || !(window.NP_CASES || []).includes(a.case_id)) throw bad('case_id is not a known case');
    if (C && C.name === a.case_id) return;
    if (!(await openCase(a.case_id))) throw unav('the case failed to load');
  },
});

function getState() {
  const idx = (C && window.NP_CASE_INDEX && window.NP_CASE_INDEX[C.name]) || {};
  const st = { schema: 1, busy: loadCount > 0, case: null };
  if (!C) return st;
  const cv = cursorVox(), lat = labelAt(cursor);
  st.case = { id: C.name, patient_id: D.patient_id || idx.patient_id || C.name, dataset: D.dataset,
    timepoint: D.timepoint || idx.timepoint || null, siblings: (D.siblings || []).slice() };
  const cur = D.modalities.find((m) => m.key === $('modSel').value);
  st.modality = cur ? cur.canonical : null;
  st.available_modalities = D.modalities.map((m) => ({ canonical: m.canonical, label: m.label, note: m.note || null }));
  st.brain = { visible: !!brainMesh && $('vBrain').checked, opacity: +$('brainOp').value / 100 };
  st.head = { present: headPresent(), visible: headPresent() && $('vHead').checked, opacity: +$('headOp').value / 100 };
  st.structures = {};
  for (const lb of D.labels) {
    const s = C.stats && C.stats[lb.id];
    st.structures[lb.key] = { id: lb.id, name: lb.name, visible: !!showL[lb.id], highlighted: hlId === lb.id,
      volume_ml: s && typeof s.volume_ml === 'number' ? s.volume_ml : null };
  }
  const hl = hlId !== null ? LBY[hlId] : null;
  st.highlight = hl ? hl.key : null;
  st.cursor = { mm: cursor.map(r2), vox: cv, structure_at_cursor: lat && LBY[lat] ? LBY[lat].key : null };
  st.camera = { preset: lastPreset, position: camera.position.toArray().map((v) => Math.round(v * 10) / 10),
    target: controls.target.toArray().map((v) => Math.round(v * 10) / 10) };
  st.target_mm = target ? target.map(r2) : null;
  st.features = { atlas: !!D.features.atlas, vessel: !!D.features.vessel, paths: !!D.features.paths };
  st.notes = (D.notes || []).slice();
  return st;
}

let flashT = null;
function flash() {      // 에이전트가 이 패널을 조작했음을 1.5초 동안 표시한다 (활성 패널은 바뀌지 않는다)
  paneRoot.classList.add('aiflash'); clearTimeout(flashT);
  flashT = setTimeout(() => paneRoot.classList.remove('aiflash'), 1500);
}
async function execute(cmd) {
  const reply = (id, error) => ({ id, ok: !error, error: error || null, state: getState(), viewer: side });
  let id = null;
  try {
    if (!cmd || typeof cmd !== 'object' || Array.isArray(cmd)) throw bad('command must be an object');
    if (typeof cmd.id === 'string' || typeof cmd.id === 'number') id = cmd.id;
    for (const k of Object.keys(cmd)) if (!['id', 'name', 'args', 'case_id'].includes(k)) throw bad('unknown command field: ' + k.slice(0, 40));
    if (typeof cmd.name !== 'string') throw bad('name must be a string');
    if (loadCount > 0) throw new CmdError('busy', 'a case is loading');
    if (typeof cmd.case_id === 'string' && (!C || C.name !== cmd.case_id)) throw new CmdError('stale_command', 'command was issued for another case');
    const fn = HANDLERS[cmd.name] || INTERNAL[cmd.name];
    if (!fn) throw new CmdError('unknown_command', 'command is not in the allow-list');
    if (!C && HANDLERS[cmd.name]) throw unav('no case is loaded');
    await fn(cmd.args);
    if (HANDLERS[cmd.name]) { $('status').textContent = '에이전트 명령: ' + cmd.name; flash(); }   // 허용 목록 이름만 표시한다
    return reply(id, null);
  } catch (err) {
    if (err instanceof CmdError) return reply(id, { code: err.code, message: err.message });
    console.error(err);
    return reply(id, { code: 'unavailable', message: 'internal error' });
  }
}



/* ---------- 시작 ---------- */
init3D();
applyDescriptor(BRATS_DEFAULT_META);
bindUI();
buildAtlasUI();
bindVesselUI();
return { side, paneRoot, sideRoot, execute, getState, snapshot, restore, releaseCase, openCase, pause, resume, dispose,
  get slice() { return JSON.parse(JSON.stringify(sv)); },
  get renderCalls() { return renderCalls; }, get paused() { return paused; },
  caseName: () => (C ? C.name : null), isLoading: () => loadCount > 0,
  get camera() { return camera; }, get renderer() { return renderer; }, get C() { return C; }, get paths() { return paths; },
  get results() { return results; }, get target() { return target; }, get head() { return headMesh; }, get tumorMeshes() { return tumorMeshes; } };
}

/* 상태 schema 2: 패널별 schema-1 상태 + 레이아웃. 활성 패널의 schema-1 필드는 최상위에도 펼쳐서 기존 소비자가 그대로 읽는다. */
function getFullState() {
  const vs = { left: viewers.left ? viewers.left.getState() : null, right: viewers.right ? viewers.right.getState() : null };
  const ws = window.CaseWorkspace;
  const layout = ws ? ws.layout : { mode: 'single', ratio: 0.5, maximized: null };
  return Object.assign({}, vs[activeSide] || vs.left, { schema: 2, layout, active: activeSide, viewers: vs });
}
/* 명령 봉투: viewer(left|right|active, 기본 active)는 명령을 보낼 패널만 정한다. 활성 패널은 바꾸지 않는다. */
async function executeOn(cmd) {
  if (!cmd || typeof cmd !== 'object' || Array.isArray(cmd) || !Object.prototype.hasOwnProperty.call(cmd, 'viewer')) return activeViewer().execute(cmd);
  const { viewer, ...rest } = cmd;
  const id = typeof cmd.id === 'string' || typeof cmd.id === 'number' ? cmd.id : null;
  const act = activeViewer();
  if (viewer !== 'left' && viewer !== 'right' && viewer !== 'active') return { id, ok: false, error: { code: 'invalid_args', message: 'viewer must be left, right or active' }, state: act.getState(), viewer: null };
  const target = viewer === 'active' ? act : viewers[viewer];
  if (!target) return { id, ok: false, error: { code: 'no_such_viewer', message: 'there is no ' + viewer + ' panel' }, state: act.getState(), viewer: null };
  return target.execute(rest);
}
window.CaseLens = Object.freeze({ execute: executeOn, getState: getFullState, version: 1 });

/* ---------- 시작 ---------- */
(function () {
  const pop = document.getElementById('helpPop'), hb = document.getElementById('helpBtn');
  hb.addEventListener('click', (e) => { e.stopPropagation(); const o = pop.classList.toggle('open'); hb.setAttribute('aria-expanded', String(o)); });
  document.addEventListener('click', (e) => { if (!pop.contains(e.target)) { pop.classList.remove('open'); hb.setAttribute('aria-expanded', 'false'); } });
})();
const tpl = { pane: document.getElementById('paneL').cloneNode(true), side: document.getElementById('sideWrap').cloneNode(true) };   // 처음 상태의 사본 (오른쪽 패널용)
viewers.left = createViewer('left', document.getElementById('paneL'), document.getElementById('sideWrap'));
function setActiveSide(side) {
  const v = viewers[side]; if (!v) return false;
  activeSide = side;
  const holder = document.getElementById('left');
  if (holder.firstElementChild !== v.sideRoot) holder.replaceChildren(v.sideRoot);   // 왼쪽 사이드바는 활성 패널의 사본을 보여 준다
  document.querySelectorAll('#workspace > .pane').forEach((p) => p.classList.toggle('active', p === v.paneRoot));
  return true;
}
window.CaseViewers = Object.freeze({
  get active() { return activeSide; },
  sides: () => Object.keys(viewers),
  get: (side) => viewers[side] || null,
  setActive: setActiveSide,
  create(side) {                          // 오른쪽 패널을 만든다 (WebGL 컨텍스트가 하나 늘어난다)
    if (side !== 'right' || viewers.right) return viewers[side] || null;
    const pane = tpl.pane.cloneNode(true), sw = tpl.side.cloneNode(true);
    pane.id = 'paneR'; pane.dataset.side = 'right'; sw.id = 'sideWrapR';
    document.getElementById('workspace').appendChild(pane);
    viewers.right = createViewer('right', pane, sw);
    return viewers.right;
  },
  destroy(side) {
    const v = viewers[side]; if (side !== 'right' || !v) return false;
    if (activeSide === 'right') setActiveSide('left');
    delete viewers.right; v.dispose(); v.paneRoot.remove();
    return true;
  },
});
const want = new URLSearchParams(location.search).get('case');
const list = window.NP_CASES || [];
if (list.length) {
  const first = list.includes(want) ? want : list.includes('ReMIND-013_pre') ? 'ReMIND-013_pre' : list[0];
  viewers.left.sideRoot.querySelector('#caseSel').value = first; viewers.left.openCase(first);
} else {
  const ld = document.getElementById('loading');
  ld.style.display = 'flex'; ld.textContent = 'data/ 폴더에 케이스 데이터가 없어요. python -m neuropath3d.export_web 을 먼저 실행하세요.';
}
window.NP = { snapshot: (s) => activeViewer().snapshot(s), restore: (s) => activeViewer().restore(s),
  releaseCase: (n) => !shownCases().includes(n) && activeViewer().releaseCase(n),
  get cache() { return caseCache; }, get camera() { return activeViewer().camera; }, get renderer() { return activeViewer().renderer; },
  get C() { return activeViewer().C; }, get paths() { return activeViewer().paths; }, get results() { return activeViewer().results; },
  get target() { return activeViewer().target; }, get head() { return activeViewer().head; }, get tumorMeshes() { return activeViewer().tumorMeshes; } };
})();
