// run: node --test site/test/missing.test.js
// site.js runs here against a small fake page, once with the data file blocked and once with a real one
const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const read = (f) => fs.readFileSync(path.join(__dirname, '..', f), 'utf8');

function el() {
  const cls = new Set();
  return {
    textContent: '', hidden: true, href: '', offsetHeight: 56, complete: false, naturalWidth: 1,
    style: { setProperty() {} },
    classList: { add: (c) => cls.add(c), remove: (c) => cls.delete(c), contains: (c) => cls.has(c) },
    addEventListener() {}
  };
}

async function load(fetchResult) {
  const els = new Map(), calls = [];
  const get = (s) => { if (!els.has(s)) { const e = el(); e.closest = () => get(s + ' li'); els.set(s, e); } return els.get(s); };
  const scene = { setDigits: (d) => calls.push(['setDigits', d.join('')]), seedTube() {}, start() {}, resize() {} };
  const ctx = {
    console, Promise, location: { search: '' },
    document: { documentElement: el(), querySelector: get, querySelectorAll: () => [], addEventListener() {} },
    fetch: () => fetchResult,
    addEventListener() {}, requestAnimationFrame() {},
    Geometry: { PIPE: { riserX: 0 } },
    Scene: { create: () => { calls.push(['create']); return scene; } }
  };
  ctx.window = ctx;
  vm.createContext(ctx);
  vm.runInContext(read('page.js'), ctx);
  vm.runInContext(read('site.js'), ctx);
  for (let i = 0; i < 20; i++) await new Promise((r) => setImmediate(r));
  return { get, calls };
}

test('the footer holds one plain line for counts that could not load, hidden until then', () => {
  assert.match(read('index.html'), /<li id="liNone" hidden>Counts could not load<\/li>/);
});

test('a blocked data file shows the footer line and builds no machine with a made-up 0', async () => {
  const { get, calls } = await load(Promise.reject(new Error('blocked')));
  assert.strictEqual(get('#liNone').hidden, false, 'the footer line stays hidden');
  assert.deepStrictEqual(calls, [], 'the machine was built and its wheels set');
  assert.strictEqual(get('#ltxt').textContent, 'Counts could not load');
  assert.strictEqual(get('#vLife').textContent, '');
  assert.strictEqual(get('#vWin').textContent, '');
});

test('a data file that answers with an error, or holds no all-time count, is treated as a blocked one', async () => {
  for (const r of [{ ok: false }, { ok: true, json: () => Promise.resolve({ clones: {} }) }]) {
    const { get, calls } = await load(Promise.resolve(r));
    assert.strictEqual(get('#liNone').hidden, false);
    assert.deepStrictEqual(calls, []);
  }
});

test('a real data file still shows the real counts on the wheels and in the footer, and no error line', async () => {
  const m = { clones: { lifetime: 8468, last14d: 2342 } };
  const { get, calls } = await load(Promise.resolve({ ok: true, json: () => Promise.resolve(m) }));
  assert.deepStrictEqual(calls, [['create'], ['setDigits', '0008468']]);
  assert.strictEqual(get('[data-k="lifetime"]').textContent, '8,468');
  assert.strictEqual(get('[data-k="lifetime"] li').hidden, false);
  assert.strictEqual(get('#liNone').hidden, true);
  assert.strictEqual(get('#vLife').textContent, '8,468');
});
