/* clonometer page: what the page may say about the data file, and how it reacts to a lost graphics context. No DOM here, so node can test it. */
(function (root) {
  'use strict';
  var whole = function (n) { return typeof n === 'number' && isFinite(n) && n >= 0 && Math.floor(n) === n; };

  // the machine shows the real counts from the data file: the reels the all-time total, the small screen the 14-day total.
  // The file holds only the 14-day sum, so its 14 day beads share that sum evenly (the newest days take the remainder).
  // No file or no all-time count: null, so the page says the counts could not load and never shows a made-up 0.
  function machineNumbers(m) {
    var c = (m && m.clones) || {}, life = c.lifetime;
    if (!whole(life)) return null;
    if (!whole(c.last14d)) return { life: life, win: [] };
    var base = Math.floor(c.last14d / 14), rest = c.last14d - base * 14, win = [];
    for (var i = 0; i < 14; i++) win.push(base + (i >= 14 - rest ? 1 : 0));
    return { life: life, win: win };
  }

  // stars and watchers show from 10 stars; before that the footer shows clones only
  function showStars(m) { return !!m && whole(m.stars) && m.stars >= 10; }
  // the label of the cross-repository total: the sum over every public repository that runs clonometer
  function totalLabel(m) {
    var tc = m && m.totalCounted;
    return tc && whole(tc.repos) && tc.repos > 0 ? 'Globally tracked clones' : null;
  }

  // the scene runs only while the page is visible and the graphics context is alive; a restored context rebuilds the scene and resumes it
  function watch(canvas, doc, scene, onFail) {
    var lost = false;
    canvas.addEventListener('webglcontextlost', function (e) { e.preventDefault(); lost = true; scene.stop(); });
    canvas.addEventListener('webglcontextrestored', function () {
      if (!scene.restore()) { onFail(); return; }
      lost = false; if (!doc.hidden) scene.start();
    });
    doc.addEventListener('visibilitychange', function () { if (doc.hidden) scene.stop(); else if (!lost) scene.start(); });
  }

  var api = { machineNumbers: machineNumbers, showStars: showStars, totalLabel: totalLabel, watch: watch };
  if (typeof module !== 'undefined' && module.exports) module.exports = api; else root.Page = api;
})(typeof window !== 'undefined' ? window : globalThis);
