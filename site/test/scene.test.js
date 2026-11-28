// run: node --test site/test/scene.test.js
const test = require('node:test');
const assert = require('node:assert');

global.window = { Geometry: require('../geometry.js') };
global.document = { createElement: () => ({ getContext: () => ({}) }) };
require('../scene.js');
const { turn } = global.window.Scene;

// feeds turn() the frame times of a screen at hz for ten seconds, with a little timing noise, and lists the frames drawn
function drawn(hz, jitter = 0.4) {
  const out = [];
  let next = 0;
  for (let i = 0; i < hz * 10; i++) {
    const now = 1000 + (i * 1000) / hz + (i % 3 - 1) * jitter;
    const t = turn(next, now);
    if (t >= 0) { next = t; out.push(i); }
  }
  return out;
}

test('the animating scene draws on average 55 to 60 times a second on 75 Hz and 144 Hz screens', () => {
  for (const hz of [75, 144]) {
    const perSecond = drawn(hz).length / 10;
    assert.ok(perSecond >= 55 && perSecond <= 60, hz + ' Hz drew ' + perSecond + ' a second');
  }
});

test('the animating scene draws every frame of a 60 Hz screen', () => {
  assert.strictEqual(drawn(60).length, 600);
});

test('after a pause the next frame draws at once, with no burst to catch up', () => {
  const after = turn(1000, 9000);
  assert.ok(after > 9000);
  assert.strictEqual(turn(after, 9005), -1);
});
