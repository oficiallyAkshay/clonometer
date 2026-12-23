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

// projects a scene point through the resting camera the way the shader does and gives its horizontal place on screen, -1 left edge to 1 right edge
function screenX(cam, asp, p) {
  const th = Number(/TH=([\d.]+)/.exec(global.window.Scene.source)[1]);
  const dist = cam.span / (2 * th * asp), t = [cam.tx, cam.ty, 0];
  const ro = [t[0] + dist * Math.sin(cam.yaw) * Math.cos(cam.pit), t[1] + dist * Math.sin(cam.pit), t[2] + dist * Math.cos(cam.yaw) * Math.cos(cam.pit)];
  const fw = t.map((v, i) => v - ro[i]), n = Math.hypot(...fw);
  const rt = [-fw[2] / n, 0, fw[0] / n], m = Math.hypot(...rt);
  const v = p.map((c, i) => c - ro[i]);
  const along = (v[0] * fw[0] + v[1] * fw[1] + v[2] * fw[2]) / n, across = (v[0] * rt[0] + v[2] * rt[2]) / m;
  return across / along / (asp * th);
}

test('on a phone the resting camera shows both ends of the housing and the pipe', () => {
  const { PIPE } = global.window.Geometry;
  const cam = global.window.Scene.homeCam(true);
  const ends = [
    [-4, 1.95, 0], [-4, -1.95, 0], [4, 1.95, 0], [4, -1.95, 0],    // the housing's front corners
    [PIPE.riserX - PIPE.tubeR, 0, PIPE.z + PIPE.tubeR],             // the riser on the left
    [PIPE.riserX - PIPE.tubeR, PIPE.bendCY, PIPE.z + PIPE.tubeR],
    [4.74, PIPE.runY, PIPE.z + PIPE.tubeR]                          // the taped blind end on the right
  ];
  // 390x844 with the bar below the canvas, and the widest frame still read as portrait
  for (const asp of [390 / 540, 0.89]) {
    for (const p of ends) {
      const x = screenX(cam, asp, p);
      assert.ok(Math.abs(x) < 0.98, 'point ' + p + ' sits at ' + x.toFixed(3) + ' of the half width at aspect ' + asp.toFixed(2));
    }
  }
});
