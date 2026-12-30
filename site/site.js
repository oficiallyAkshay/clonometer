/* clonometer page: the machine replays the real clone counts, the bar shows the numbers. */
(function () {
  'use strict';
  var REPO_SLUG = 'oficiallyAkshay/clonometer';
  var RX = window.Geometry.PIPE.riserX;

  var $ = function (s) { return document.querySelector(s); };
  var $$ = function (s) { return Array.prototype.slice.call(document.querySelectorAll(s)); };
  var root = document.documentElement;
  var reduce = (window.matchMedia && matchMedia('(prefers-reduced-motion: reduce)').matches) || /[?&]still\b/.test(location.search);
  if (reduce) root.classList.add('rm');
  var fmt = function (n) { return Math.round(n).toLocaleString('en-US'); };

  $('#lRepo').href = 'https://github.com/' + REPO_SLUG;

  /* ---------- the machine's numbers: the real counts from metrics.json, set once it loads; the balls only replay them ---------- */
  var S = { life: null, win: [], fig: null };
  function digitsOf(n) { var s = String(n); while (s.length < 7) s = '0' + s; return s.slice(-7).split('').map(Number); }
  function show() { vLife.textContent = S.life === null ? '' : fmt(S.life); vWin.textContent = S.fig === null ? '' : fmt(S.fig); }

  var vLife = $('#vLife'), vWin = $('#vWin');
  var scene = null;
  function onWindow(total) { S.fig = total; show(); }

  /* ---------- the bar: numbers from metrics.json; a number the file lacks stays hidden ---------- */
  function putFooter(m) {
    m = m || {};
    function put(k, v, li) { var el = document.querySelector('[data-k="' + k + '"]'); var on = typeof v === 'number' && v > 0; if (on) el.textContent = fmt(v); (li || el.closest('li')).hidden = !on; }
    var starry = Page.showStars(m);
    put('stars', starry ? m.stars : null); put('forks', m.forks); put('watchers', starry ? m.watchers : null);
    var tc = m.totalCounted || {}, label = Page.totalLabel(m);
    put('last14d', m.clones && m.clones.last14d); put('lifetime', m.clones && m.clones.lifetime);
    put('totalCounted', label ? tc.clones : null);
    put('repos', tc.repos);
    if (tc.repos > 0) $('[data-k="repos"]').textContent += ' repos';
  }
  function getMetrics() { return fetch('metrics.json', { cache: 'no-store' }).then(function (r) { return r.ok ? r.json() : null; }).catch(function () { return null; }); }
  var metricsP = getMetrics(), retryBtn = $('#retry');

  /* ---------- scene ---------- */
  var canvas = $('#gl');
  // the loading panel stays in place; with no 3D support, or no counts to show, only its words change
  function noGL(why) { root.classList.add('nogl'); root.classList.remove('glon'); canvas.style.display = 'none'; $('#ltxt').textContent = why || 'This view needs WebGL 2'; }
  function barH() { root.style.setProperty('--barH', $('#bar').offsetHeight + 'px'); }
  barH(); addEventListener('resize', barH);
  show();

  var fontsReady = Promise.resolve();

  // no counts: the panel offers Try again, which fetches the file once more and runs the page start again
  function failed() { retryBtn.textContent = 'Try again'; retryBtn.hidden = false; noGL('Counts could not load'); }
  retryBtn.addEventListener('click', function () {
    retryBtn.hidden = true; $('#ltxt').textContent = 'Loading the machine'; root.classList.remove('nogl'); canvas.style.display = '';
    var p = getMetrics(); p.then(putFooter); begin(p);
  });
  metricsP.then(putFooter);
  begin(metricsP);
  function begin(mp) { Promise.all([fontsReady, mp]).then(function (r) {
    var n = Page.machineNumbers(r[1]), ok = false;
    // no counts: the loading panel in the centre says so once, the footer counts stay hidden, and the wheels are never built to show a 0
    if (!n) { failed(); return; }
    S.life = n.life; S.win = n.win; S.fig = n.win.reduce(function (a, b) { return a + b; }, 0); show();
    if (/[?&]nogl\b/.test(location.search)) { noGL(); return; }
    try { scene = window.Scene.create(canvas, { reduce: reduce, replay: !reduce, win: S.win, full: Math.max(1, S.fig / 14 * 4), onWindow: onWindow }); ok = !!scene; } catch (e) { console.warn(e); scene = null; }
    if (!ok) { noGL(); return; }
    scene.setDigits(digitsOf(S.life), !reduce);
    root.setAttribute('data-reels', digitsOf(S.life).join(''));   // the draw reads this mark and the footer count, and refuses a picture where they differ
    scene.seedTube(S.win, reduce ? [{ c: 90, x: RX, y: 0.8, z: -1.1 }, { c: 400, x: RX, y: 2.4, z: -1.1 }, { c: 60, x: -4.2, y: 2.0, z: -0.2 }] : []);
    scene.start();
    // still mode has drawn its resting frame inside start(), so it shows at once; the moving scene waits two frames
    function showScene() { canvas.classList.add('on'); root.classList.add('glon'); }
    if (reduce) showScene(); else requestAnimationFrame(function () { requestAnimationFrame(showScene); });
    addEventListener('resize', function () { scene.resize(); });
    if (window.ResizeObserver) new ResizeObserver(function () { barH(); scene.resize(); }).observe($('#bar'));
    Page.watch(canvas, document, scene, noGL);
  }); }
})();
