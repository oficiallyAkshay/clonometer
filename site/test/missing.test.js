// run: node --test site/test/missing.test.js
// site.js runs here against a small fake page, once with the data file blocked and once with a real one
const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const read = (f) => fs.readFileSync(path.join(__dirname, '..', f), 'utf8');

function el(clicks) {
  const cls = new Set();
  return {
    textContent: '', hidden: true, href: '', offsetHeight: 56, complete: false, naturalWidth: 1,
    style: { setProperty() {} }, setAttribute() {},
    classList: { add: (c) => cls.add(c), remove: (c) => cls.delete(c), contains: (c) => cls.has(c) },
    addEventListener(t, f) { if (t === 'click') clicks.push(f); }
  };
}

async function load(fetchResult, later) {
  const els = new Map(), calls = [], clicks = [];
  let fetches = 0;
  const get = (s) => { if (!els.has(s)) { const e = el(clicks); e.closest = () => get(s + ' li'); els.set(s, e); } return els.get(s); };
  const scene = { setDigits: (d) => calls.push(['setDigits', d.join('')]), seedTube() {}, start() {}, resize() {} };
  const ctx = {
    console, Promise, location: { search: '' },
    document: { documentElement: el([]), querySelector: get, querySelectorAll: () => [], addEventListener() {} },
    fetch: () => { fetches++; return fetches > 1 && later ? later : fetchResult; },
    addEventListener() {}, requestAnimationFrame() {},
    Geometry: { PIPE: { riserX: 0 } },
    Scene: { create: () => { calls.push(['create']); return scene; } }
  };
  ctx.window = ctx;
  vm.createContext(ctx);
  vm.runInContext(read('page.js'), ctx);
  vm.runInContext(read('site.js'), ctx);
  for (let i = 0; i < 20; i++) await new Promise((r) => setImmediate(r));
  return { get, calls, clicks, settle: async () => { for (let i = 0; i < 20; i++) await new Promise((r) => setImmediate(r)); } };
}

test('the page says the counts could not load in one place only, the centre panel', () => {
  assert.doesNotMatch(read('index.html'), /liNone|could not load/i);
  assert.strictEqual(read('site.js').match(/Counts could not load/g).length, 1);
});

const COUNTS = ['stars', 'forks', 'watchers', 'last14d', 'lifetime', 'totalCounted', 'repos'];

test('a blocked data file shows the message in the centre, no count in the footer, and builds no machine with a made-up 0', async () => {
  const { get, calls } = await load(Promise.reject(new Error('blocked')));
  for (const k of COUNTS) assert.strictEqual(get('[data-k="' + k + '"] li').hidden, true, k + ' shows in the footer');
  assert.deepStrictEqual(calls, [], 'the machine was built and its wheels set');
  assert.strictEqual(get('#ltxt').textContent, 'Counts could not load');
  assert.strictEqual(get('#vLife').textContent, '');
  assert.strictEqual(get('#vWin').textContent, '');
});

test('a data file that answers with an error, or holds no all-time count, is treated as a blocked one', async () => {
  for (const r of [{ ok: false }, { ok: true, json: () => Promise.resolve({ clones: {} }) }]) {
    const { get, calls } = await load(Promise.resolve(r));
    assert.strictEqual(get('#ltxt').textContent, 'Counts could not load');
    assert.deepStrictEqual(calls, []);
  }
});

test('a real data file still shows the real counts on the wheels and in the footer, and no error message', async () => {
  const m = { clones: { lifetime: 8468, last14d: 2342 } };
  const { get, calls } = await load(Promise.resolve({ ok: true, json: () => Promise.resolve(m) }));
  assert.deepStrictEqual(calls, [['create'], ['setDigits', '0008468']]);
  assert.strictEqual(get('[data-k="lifetime"]').textContent, '8,468');
  assert.strictEqual(get('[data-k="lifetime"] li').hidden, false);
  assert.notStrictEqual(get('#ltxt').textContent, 'Counts could not load');
  assert.strictEqual(get('#vLife').textContent, '8,468');
});

test('with the counts request failed, a Try again control shows and pressing it fetches again and loads the counts', async () => {
  const m = { clones: { lifetime: 8468, last14d: 2342 } };
  const { get, calls, clicks, settle } = await load(Promise.reject(new Error('blocked')), Promise.resolve({ ok: true, json: () => Promise.resolve(m) }));
  assert.strictEqual(get('#retry').hidden, false);
  assert.strictEqual(get('#retry').textContent, 'Try again');
  assert.strictEqual(clicks.length, 1);
  clicks[0]();
  await settle();
  assert.deepStrictEqual(calls, [['create'], ['setDigits', '0008468']]);
  assert.strictEqual(get('#retry').hidden, true);
  assert.strictEqual(get('#vLife').textContent, '8,468');
  assert.strictEqual(get('[data-k="lifetime"] li').hidden, false);
});
