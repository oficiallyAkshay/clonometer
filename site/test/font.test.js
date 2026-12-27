// run: node --test site/test/font.test.js
const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const path = require('node:path');

const read = (...p) => fs.readFileSync(path.join(__dirname, '..', '..', ...p), 'utf8');
const stack = s => s.replace(/\s+/g, '');

test('no site script or card page names the removed font', () => {
  for (const f of [['site', 'site.js'], ['site', 'scene.js'], ['scripts', 'social-card.html']]) {
    assert.ok(!/archivo/i.test(read(...f)), f.join('/') + ' still names the removed font');
  }
});

test('the scene and the card page use the stack the style file names', () => {
  const sans = stack(/--sans:\s*([^;]+);/.exec(read('site', 'style.css'))[1]);
  const scene = stack(/var SANS = '([^']+)'/.exec(read('site', 'scene.js'))[1]);
  const card = stack(/font-family:([^;}]+)/.exec(read('scripts', 'social-card.html'))[1]);
  assert.strictEqual(scene, sans);
  assert.strictEqual(card, sans);
});
