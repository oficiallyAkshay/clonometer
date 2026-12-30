// run: node --test site/test/still.test.js
// Runs the real headless Chrome draw of site/index.html?still, the one the site workflow uses for the README
// picture, on a copy of the site with sample numbers. The dumped page must carry data-rest="1" on the canvas
// and glon on the html element. A second draw stops every animation frame, as headless virtual time sometimes
// does: still mode must not depend on them.
const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const http = require('node:http');
const { spawn, spawnSync } = require('node:child_process');

const SITE = path.join(__dirname, '..');
const chrome = ['google-chrome', 'chromium', 'chromium-browser', 'chrome'].find((b) => spawnSync('which', [b]).status === 0);
const skip = !chrome && !process.env.CI ? 'no Chrome on this machine' : false;

const METRICS = { updated: '2026-01-01', stars: 0, forks: 0, watchers: 0, clones: { lifetime: 18063, last14d: 420 }, totalCounted: { clones: 18063, repos: 3 } };
const TYPES = { '.html': 'text/html', '.js': 'text/javascript', '.css': 'text/css', '.json': 'application/json', '.svg': 'image/svg+xml', '.png': 'image/png' };

function serve(dir) {
  const srv = http.createServer((req, res) => {
    const f = path.join(dir, decodeURIComponent(req.url.split('?')[0]));
    if (!f.startsWith(dir) || !fs.existsSync(f) || fs.statSync(f).isDirectory()) { res.writeHead(404); res.end(); return; }
    res.writeHead(200, { 'content-type': TYPES[path.extname(f)] || 'application/octet-stream' });
    res.end(fs.readFileSync(f));
  });
  return new Promise((ok) => srv.listen(0, '127.0.0.1', () => ok(srv)));
}

async function draw(noFrames) {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'still-'));
  fs.cpSync(SITE, path.join(dir, 'site'), { recursive: true, filter: (s) => !s.includes(path.sep + 'test') });
  fs.writeFileSync(path.join(dir, 'site', 'metrics.json'), JSON.stringify(METRICS));
  if (noFrames) {
    const p = path.join(dir, 'site', 'index.html');
    fs.writeFileSync(p, fs.readFileSync(p, 'utf8').replace('<head>', '<head><script>window.requestAnimationFrame = function () { return 1; };</script>'));
  }
  const srv = await serve(dir);
  try {
    const url = `http://127.0.0.1:${srv.address().port}/site/index.html?still`;
    return await new Promise((ok, bad) => {
      const c = spawn(chrome, ['--headless=new', '--no-sandbox', '--hide-scrollbars', '--window-size=1280,800',
        '--use-angle=swiftshader', '--enable-unsafe-swiftshader', '--virtual-time-budget=15000', '--dump-dom', url], { stdio: ['ignore', 'pipe', 'ignore'] });
      let out = '';
      const timer = setTimeout(() => { c.kill('SIGKILL'); bad(new Error('Chrome did not finish')); }, 90000);
      c.stdout.on('data', (d) => { out += d; });
      c.on('close', () => { clearTimeout(timer); ok(out); });
    });
  } finally { srv.close(); fs.rmSync(dir, { recursive: true, force: true }); }
}

for (const [name, noFrames] of [['the still draw', false], ['the still draw with no animation frames', true]]) {
  test(name + ' marks the canvas at rest and the page glon', { skip, timeout: 120000 }, async () => {
    const dom = await draw(noFrames);
    assert.match(dom, /<html[^>]*class="[^"]*\bglon\b/, 'no glon on the html element');
    assert.match(dom, /<canvas[^>]*\bdata-rest="1"/, 'no data-rest on the canvas');
    assert.match(dom, /data-reels="0018063"/);
  });
}
