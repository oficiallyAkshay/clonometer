// run: node --test site/test/
const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const path = require('node:path');
const Page = require('../page.js');

const read = (f) => fs.readFileSync(path.join(__dirname, '..', f), 'utf8');

test('the page holds no sample numbers to fall back on', () => {
  assert.doesNotMatch(read('site.js'), /FALLBACK|1200|\b168\b/);
});

test('the cross-repository total shows only when some repository was counted', () => {
  assert.strictEqual(Page.totalLabel({ totalCounted: { clones: 18304, repos: 8 } }), 'Globally tracked clones');
  assert.strictEqual(Page.totalLabel({}), null);
  assert.strictEqual(Page.totalLabel({ totalCounted: { repos: 0 } }), null);
});


test('every number in the footer starts hidden and empty, so a failed fetch leaves none', () => {
  const html = read('index.html');
  const items = (html.match(/<li [^\n]*<\/li>/g) || []).filter((li) => li.includes('data-k='));
  assert.ok(items.length >= 5, 'found ' + items.length + ' footer items');
  for (const li of items) {
    assert.match(li, /^<li[^>]*\bhidden\b/, li.slice(0, 60));
    assert.match(li, /data-k="[^"]+"[^>]*><\/b>/, 'a number is baked in: ' + li.slice(-40));
  }
});

test('the machine shows the real counts from the data file: the reels the all-time total, the small screen the 14-day total', () => {
  const n = Page.machineNumbers({ clones: { lifetime: 8468, last14d: 2342 } });
  assert.strictEqual(n.life, 8468);
  assert.strictEqual(n.win.length, 14);
  assert.strictEqual(n.win.reduce((a, b) => a + b, 0), 2342, 'the 14 day beads add up to the real 14-day count');
  assert.ok(n.win.every((v) => Number.isInteger(v) && v >= 0));
});

test('with no data file the machine shows no count at all, never a made-up one', () => {
  for (const m of [null, {}, { clones: {} }, { clones: { lifetime: -1, last14d: 'x' } }]) {
    assert.strictEqual(Page.machineNumbers(m), null);
  }
  assert.deepStrictEqual(Page.machineNumbers({ clones: { lifetime: 0 } }), { life: 0, win: [] }, 'a real 0 from a first run still shows');
  assert.doesNotMatch(read('site.js'), /machineCount|series\(/);
});

test('up to 820 px the counts sit in one two-column grid, so no count wraps alone onto its own row', () => {
  const rule = read('style.css').match(/@media \(max-width:820px\)\{(\.stats\{.*)\}\s*$/m);
  assert.ok(rule, 'a one-line rule for the counts on screens up to 820 px wide');
  assert.match(rule[1], /\.stats\{[^}]*display:grid[^}]*grid-template-columns:auto auto/);
  assert.doesNotMatch(read('style.css'), /max-width:600px/, 'a second, narrower grid rule');
});

test('a sideways phone gets one short footer: the stack line goes, the statement stays on one line, the counts sit in two columns', () => {
  const rule = read('style.css').match(/@media \(max-height:500px\) and \(min-width:601px\)\{([\s\S]*?)\n\}/);
  assert.ok(rule, 'a rule for a phone held sideways');
  assert.match(rule[1], /\.intro \.tech[^{]*\{display:none\}/, 'the stack line, which broke into a column of single words, is hidden');
  assert.match(rule[1], /\.intro \.sub\{[^}]*white-space:nowrap/);
  assert.match(rule[1], /\.stats\{[^}]*grid-template-columns:auto auto/);
});

test('the loading and no-3D message reads at 4.5 to 1 or more against the wall', () => {
  const css = read('style.css');
  const hex = (h) => [1, 3, 5].map((i) => parseInt(h.slice(i, i + 2), 16) / 255);
  const lum = (h) => { const [r, g, b] = hex(h).map((c) => (c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4)); return 0.2126 * r + 0.7152 * g + 0.0722 * b; };
  const vars = Object.fromEntries([...css.matchAll(/--([\w-]+):(#[0-9a-f]{6})/gi)].map((x) => [x[1], x[2]]));
  const rule = css.match(/\.ltxt\{[^}]*color:([^;}]+)/)[1].trim();
  const fg = rule.startsWith('var(') ? vars[rule.slice(6, -1)] : rule;
  const [a, b] = [lum(fg), lum(vars.wall)].sort((x, y) => y - x);
  const ratio = (a + 0.05) / (b + 0.05);
  assert.ok(ratio >= 4.5, 'contrast ' + ratio.toFixed(2) + ' to 1 for ' + fg + ' on ' + vars.wall);
});

test('stars and watchers show only from 10 stars, clones always', () => {
  assert.strictEqual(Page.showStars({ stars: 9, watchers: 4 }), false);
  assert.strictEqual(Page.showStars({ stars: 10, watchers: 4 }), true);
  assert.strictEqual(Page.showStars({}), false);
  assert.strictEqual(Page.showStars(null), false);
});

test('the footer counts row holds each clone count once, as text, with no badge beside it', () => {
  const html = read('index.html'), js = read('site.js');
  const row = html.match(/<ul class="stats" id="metrics">([\s\S]*?)<\/ul>/)[1];
  assert.doesNotMatch(row, /liBadge|<img/, 'a badge image is back in the counts row');
  assert.doesNotMatch(js, /liBadge|badge/, 'site.js still reaches for a badge');
  assert.match(row, /<li [^\n]*hidden[^\n]*<span class="key">Clones, 14 days<\/span><b data-k="last14d"><\/b><\/li>/);
  assert.match(row, /<li [^\n]*hidden[^\n]*<span class="key">Clones, all time<\/span><b data-k="lifetime"><\/b><\/li>/);
  assert.match(js, /put\('last14d', m\.clones && m\.clones\.last14d\)/);
  assert.match(js, /put\('lifetime', m\.clones && m\.clones\.lifetime\)/);
});

function fakes() {
  const calls = [], canvas = new EventTarget(), doc = new EventTarget();
  doc.hidden = false;
  const scene = { stop: () => calls.push('stop'), start: () => calls.push('start'), restore: () => { calls.push('restore'); return scene.ok; }, ok: true };
  return { calls, canvas, doc, scene };
}
const lose = (canvas) => { const e = new Event('webglcontextlost', { cancelable: true }); canvas.dispatchEvent(e); return e; };

test('a lost graphics context stops the scene timer and keeps the browser from giving up the context', () => {
  const { calls, canvas, doc, scene } = fakes();
  Page.watch(canvas, doc, scene, () => calls.push('fail'));
  const e = lose(canvas);
  assert.ok(e.defaultPrevented);
  assert.deepStrictEqual(calls, ['stop']);
});

test('a restored context rebuilds the scene and resumes the timer', () => {
  const { calls, canvas, doc, scene } = fakes();
  Page.watch(canvas, doc, scene, () => calls.push('fail'));
  lose(canvas);
  canvas.dispatchEvent(new Event('webglcontextrestored'));
  assert.deepStrictEqual(calls, ['stop', 'restore', 'start']);
});

test('showing the tab again does not restart a scene whose context is still lost', () => {
  const { calls, canvas, doc, scene } = fakes();
  Page.watch(canvas, doc, scene, () => calls.push('fail'));
  lose(canvas);
  doc.hidden = true; doc.dispatchEvent(new Event('visibilitychange'));
  doc.hidden = false; doc.dispatchEvent(new Event('visibilitychange'));
  assert.deepStrictEqual(calls, ['stop', 'stop']);
  canvas.dispatchEvent(new Event('webglcontextrestored'));
  assert.deepStrictEqual(calls, ['stop', 'stop', 'restore', 'start']);
});

test('a context restored while the tab is hidden waits for the tab', () => {
  const { calls, canvas, doc, scene } = fakes();
  Page.watch(canvas, doc, scene, () => {});
  lose(canvas); doc.hidden = true;
  canvas.dispatchEvent(new Event('webglcontextrestored'));
  doc.hidden = false; doc.dispatchEvent(new Event('visibilitychange'));
  assert.deepStrictEqual(calls, ['stop', 'restore', 'start']);
});

test('a scene that cannot be rebuilt falls back and is not started', () => {
  const { calls, canvas, doc, scene } = fakes();
  scene.ok = false;
  Page.watch(canvas, doc, scene, () => calls.push('fail'));
  lose(canvas);
  canvas.dispatchEvent(new Event('webglcontextrestored'));
  assert.deepStrictEqual(calls, ['stop', 'restore', 'fail']);
});

test('with scripts off the page hides the loading panel and links to the numbers', () => {
  const html = read('index.html');
  const block = (html.match(/<noscript>[\s\S]*?<\/noscript>/g) || []).join('\n');
  assert.match(block, /\.load\s*\{[^}]*display:\s*none/, 'the loading panel is not hidden');
  assert.match(block, /<a [^>]*href="metrics\.json"/, 'no link to the numbers');
  assert.doesNotMatch(block, /Loading the machine/);
});

test('footer stat items are no keyboard stops and keep their tip as words a reader gets', () => {
  const html = read('index.html');
  const items = (html.match(/<li [^\n]*<\/li>/g) || []).filter((li) => li.includes('data-k='));
  assert.ok(items.length >= 5);
  for (const li of items) {
    assert.doesNotMatch(li, /^<li[^>]*\btabindex\b/, li.slice(0, 60));
    const tip = li.match(/data-tip="([^"]+)"/)[1];
    assert.ok(li.includes('<span class="sr">' + tip + '</span>'), 'tip not reachable: ' + tip);
  }
});
