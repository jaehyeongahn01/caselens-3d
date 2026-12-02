// 웹 뷰어(JS)의 경로 지표를 헤드리스 Chrome으로 꺼내 JSON으로 출력한다.
// 사용: NODE_PATH=<puppeteer-core가 있는 node_modules> node js_parity_runner.js <index.html 절대경로> '<케이스 JSON 배열>' '<[[방위각,고각],...]>'
const puppeteer = require('puppeteer-core');
const CHROME = process.env.CHROME_PATH || '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome';
(async () => {
  const [html, casesJson, anglesJson] = process.argv.slice(2);
  const cases = JSON.parse(casesJson), angles = JSON.parse(anglesJson);
  const b = await puppeteer.launch({ executablePath: CHROME, headless: 'new',
    args: ['--use-angle=swiftshader', '--enable-unsafe-swiftshader', '--ignore-gpu-blocklist'] });
  const p = await b.newPage();
  await p.setViewport({ width: 1500, height: 900 });
  const errors = [];
  p.on('pageerror', (e) => errors.push(e.message));
  const ready = (name) => p.waitForFunction((n) => window.NP && window.NP.C && window.NP.C.name === n &&
    document.getElementById('loading').style.display === 'none', { timeout: 120000 }, name);
  const out = {};
  for (let i = 0; i < cases.length; i++) {
    const name = cases[i];
    if (i === 0) { await p.goto('file://' + encodeURI(html) + '?case=' + encodeURIComponent(name)); }
    else { await p.select('#caseSel', name); }
    await ready(name);
    for (const [az, el] of angles) {
      await p.$eval('#az', (e, v) => { e.value = v; e.dispatchEvent(new Event('input')); }, az);
      await p.$eval('#el', (e, v) => { e.value = v; e.dispatchEvent(new Event('input')); }, el);
      await p.click('#addAng');
    }
    out[name] = await p.evaluate(() => ({
      target: window.NP.target,
      paths: window.NP.results.map((r, i) => ({
        name: r.name, entry: r.entry, length: r.length, brain: r.brain, healthy: r.healthy, ratio: r.ratio,
        dir: window.NP.paths[i].dir,
        labels: Object.fromEntries(Object.entries(r.labels).map(([k, v]) => [k, { trav: v.trav, min: v.min, hit: v.hit }])),
      })),
    }));
  }
  await b.close();
  console.log(JSON.stringify({ errors, out }));
})().catch((e) => { console.error('ERR', e.message); process.exit(1); });
