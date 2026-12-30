const test = require('node:test');
const assert = require('node:assert');
const { check } = require('../../scripts/check-reels.js');
const page = (reels, count) => '<html data-reels="' + reels + '"><b data-k="lifetime">' + count + '</b></html>';

test('settled reels equal the footer count', () => {
  assert.ok(check(page('0017351', '17.4k')).ok);
  assert.ok(check(page('0007351', '7,351')).ok);
  assert.ok(check('<body data-reels="0017351" data-count="17.4k">').ok);
});
test('mid-roll reels that differ from the footer fail', () => {
  assert.ok(!check(page('0007351', '17.4k')).ok);
  assert.ok(!check(page('0007351', '17,351')).ok);
  assert.ok(!check('<body data-reels="" data-count="17.4k">').ok);
  assert.ok(!check('<html></html>').ok);
});
