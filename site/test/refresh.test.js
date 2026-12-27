// run: node --test site/test/
const test = require('node:test');
const assert = require('node:assert');
const { build, OWNER, REPO } = require('../refresh-metrics.js');

const API = 'https://api.github.com/';
const RAW = (name, owner = OWNER) => `${API}repos/${owner}/${name}/contents/clones.json?ref=badges`;
const SEARCH = (page = 1) => `${API}search/code?q=${encodeURIComponent(`"${OWNER}/${REPO}" path:.github/workflows`)}&per_page=100&page=${page}`;
const DAY = new Date().toISOString().slice(0, 10);
const NOW = new Date(DAY + 'T04:05:06Z');
const DAYS_AGO = (n) => new Date(Date.parse(DAY) - n * 864e5).toISOString().slice(0, 10);

function world(over) {
  const pages = Object.assign({
    [`${API}repos/${OWNER}/${REPO}`]: { stargazers_count: 4, forks_count: 1, subscribers_count: 2, open_issues_count: 5 },
    [`${API}users/${OWNER}/repos?type=owner&per_page=100`]: [{ name: REPO }, { name: 'one' }, { name: 'two' }, { name: 'plain' }],
    [`${API}rate_limit`]: { resources: { code_search: { remaining: 10 } } },
    [SEARCH()]: { items: [{ repository: { full_name: `${OWNER}/${REPO}` } }, { repository: { full_name: 'stranger/Elsewhere' } }, { repository: { full_name: 'stranger/Elsewhere' } }] },
    [RAW('Elsewhere', 'stranger')]: { total: 40, window: { count: 9 } },
    [RAW(REPO)]: { total: 2853, updated: DAY, window: { count: 527 } },
    [RAW('one')]: { total: 100, window: { count: 3 } },
    [RAW('two')]: { total: 11, window: { count: 0 } },
    [RAW('plain')]: null,                       // a repository that does not run clonometer has no numbers file
  }, over);
  // a file as the counter writes it names its repository and schema
  for (const [url, v] of Object.entries(pages)) {
    const m = /repos\/([^/]+\/[^/]+)\/contents\/clones\.json/.exec(url);
    if (m && v && typeof v === 'object' && !('schema' in v)) pages[url] = Object.assign({ schema: 1, repo: m[1] }, v);
  }
  const asked = [];
  const get = async (url) => { asked.push(url); if (!(url in pages)) throw new Error('unexpected ' + url); return pages[url]; };
  return { get, asked };
}

test('the numbers come from GitHub, dated by the run', async () => {
  const m = await build(world().get, NOW, {});
  assert.deepStrictEqual([m.stars, m.forks, m.watchers], [4, 1, 2]);
  assert.deepStrictEqual(m.clones, { lifetime: 2853, last14d: 527 });
  assert.strictEqual(m.updated, DAY);
  assert.strictEqual(m.totalCounted.updated, DAY);
});

test('the refresh asks no issue search and writes no field that nothing reads', async () => {
  const w = world();
  const m = await build(w.get, NOW, { downloads: { total: 7, last30d: 1 } });
  assert.ok(!w.asked.some((u) => u.includes('/search/issues')));
  for (const k of ['openIssues', 'downloads', 'source']) assert.ok(!(k in m), k);
  assert.ok(!('source' in m.totalCounted));
});

test('the total across repositories sums only repositories that run clonometer and says how many', async () => {
  const m = await build(world().get, NOW, {});
  assert.strictEqual(m.totalCounted.clones, 2853 + 100 + 11 + 40);
  assert.strictEqual(m.totalCounted.repos, 4);
});

test('a repository on another account that runs clonometer is found by search and counted once', async () => {
  const w = world();
  const m = await build(w.get, NOW, {});
  assert.ok(m.totalCounted.clones >= 40);
  assert.strictEqual(w.asked.filter((u) => u === RAW('Elsewhere', 'stranger')).length, 1);
});

test('search pages are followed until a short page', async () => {
  const full = Array.from({ length: 100 }, (_, i) => ({ repository: { full_name: `x/r${i}` } }));
  const w = world({ [SEARCH(1)]: { items: full }, [SEARCH(2)]: { items: [{ repository: { full_name: 'stranger/Elsewhere' } }] } });
  const get = async (u) => (u.includes('/contents/') && u.includes('/x/') ? null : w.get(u));
  const m = await build(get, NOW, {});
  assert.strictEqual(m.totalCounted.repos, 4);
});

test('a failed search still counts the owner repositories and does not stop the refresh', async () => {
  const w = world();
  const get = async (u) => { if (u.includes('/search/code')) throw new Error('answered 429'); return w.get(u); };
  const warn = console.warn; console.warn = () => {};
  try {
    const m = await build(get, NOW, {});
    assert.strictEqual(m.totalCounted.clones, 2853 + 100 + 11);
  } finally { console.warn = warn; }
});

test('repositories tracked last time are still counted when the search finds nothing', async () => {
  const w = world();
  const get = async (u) => { if (u.includes('/search/code')) throw new Error('answered 429'); return w.get(u); };
  const warn = console.warn; console.warn = () => {};
  try {
    const m = await build(get, NOW, { tracked: ['stranger/Elsewhere', 'bad name'] });
    assert.strictEqual(m.totalCounted.clones, 2853 + 100 + 11 + 40);
    assert.deepStrictEqual(m.tracked.slice().sort(), [`${OWNER}/${REPO}`, `${OWNER}/one`, `${OWNER}/two`, 'stranger/Elsewhere'].sort());
  } finally { console.warn = warn; }
});

test('the search runs at most every 3 hours and only while the quota is left', async () => {
  const w = world();
  const searches = () => w.asked.filter((u) => u.includes('/search/code')).length;
  const first = await build(w.get, NOW, {});
  assert.strictEqual(searches(), 1);
  assert.strictEqual(first.searched, NOW.toISOString());
  await build(w.get, new Date(NOW.getTime() + 3600e3), first);
  assert.strictEqual(searches(), 1);
  const later = await build(w.get, new Date(NOW.getTime() + 4 * 3600e3), first);
  assert.strictEqual(searches(), 2);
  assert.strictEqual(later.searched, new Date(NOW.getTime() + 4 * 3600e3).toISOString());
  const dry = world({ [`${API}rate_limit`]: { resources: { code_search: { remaining: 0 } } } });
  const warn = console.warn; console.warn = () => {};
  try { const m = await build(dry.get, NOW, {}); assert.strictEqual(dry.asked.filter((u) => u.includes('/search/code')).length, 0); assert.strictEqual(m.searched, null); } finally { console.warn = warn; }
});

test('a rate limited answer is retried after the wait it names', async () => {
  const realFetch = global.fetch; let calls = 0;
  global.fetch = async () => (++calls === 1 ? { status: 429, ok: false, headers: { get: () => '0' } } : { status: 200, ok: true, json: async () => ({}) });
  const fs = require('node:fs'), os = require('node:os'), path = require('node:path');
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'metrics-'));
  try { await require('../refresh-metrics.js').main(dir).catch(() => {}); assert.ok(calls >= 2); } finally { global.fetch = realFetch; fs.rmSync(dir, { recursive: true, force: true }); }
});

test('a run that cannot read one of the numbers throws and writes nothing partial', async () => {
  await assert.rejects(build(world({ [RAW(REPO)]: null }).get, NOW, {}), /clonometer/);
  await assert.rejects(build(world({ [RAW(REPO)]: { total: 'x', window: { count: 1 } } }).get, NOW, {}), /clonometer/);
  await assert.rejects(build(world({ [`${API}repos/${OWNER}/${REPO}`]: null }).get, NOW, {}), /repository/);
});

test('main starts from an empty object when no previous numbers file exists, and still fails on a bad one', async () => {
  const fs = require('node:fs'), os = require('node:os'), path = require('node:path');
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'metrics-'));
  const pages = world().get;
  const realFetch = global.fetch;
  global.fetch = async (url) => {
    const body = await pages(url);
    return { status: body === null ? 404 : 200, ok: body !== null, json: async () => body };
  };
  try {
    await require('../refresh-metrics.js').main(dir);
    const written = JSON.parse(fs.readFileSync(path.join(dir, 'metrics.json'), 'utf8'));
    assert.ok(!('downloads' in written));
    assert.strictEqual(written.clones.lifetime, 2853);
    fs.writeFileSync(path.join(dir, 'metrics.json'), '{ not json');
    await assert.rejects(require('../refresh-metrics.js').main(dir), SyntaxError);
  } finally {
    global.fetch = realFetch;
    fs.rmSync(dir, { recursive: true, force: true });
  }
});

// runs main with fetch stubbed: every page from world(), except the reads in `special`, which return the given response
async function runMain(special) {
  const fs = require('node:fs'), os = require('node:os'), path = require('node:path');
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'metrics-'));
  const pages = world().get, realFetch = global.fetch, warn = console.warn, warned = [];
  console.warn = (m) => warned.push(m);
  global.fetch = async (url) => {
    if (url in special) return special[url];
    const body = await pages(url);
    return { status: body === null ? 404 : 200, ok: body !== null, json: async () => body };
  };
  try {
    await require('../refresh-metrics.js').main(dir);
    return { written: JSON.parse(fs.readFileSync(path.join(dir, 'metrics.json'), 'utf8')), warned };
  } finally { global.fetch = realFetch; console.warn = warn; fs.rmSync(dir, { recursive: true, force: true }); }
}
const answer = (status, headers = {}, json) => ({ status, ok: status < 300, headers: { get: (k) => headers[k] ?? null }, json: json || (async () => ({})) });
const STRANGER = RAW('Elsewhere', 'stranger');

test('another person\'s repository that redirects, refuses the read or holds a bad file is skipped and named', async () => {
  const cases = {
    redirect: answer(301), blocked: answer(451), refused: answer(403),
    'invalid file': answer(200, {}, async () => { throw new SyntaxError('bad'); }),
    'wrong shape': answer(200, {}, async () => ['x']),
  };
  for (const [name, res] of Object.entries(cases)) {
    const { written, warned } = await runMain({ [STRANGER]: res });
    assert.strictEqual(written.totalCounted.clones, 2853 + 100 + 11, name);
    assert.ok(warned.some((m) => m.includes('skipped stranger/Elsewhere')), name);
  }
});

test('a rate limit, a server error or a network error on another person\'s repository still fails the refresh', async () => {
  for (const res of [answer(429), answer(403, { 'x-ratelimit-remaining': '0' }), answer(403, { 'retry-after': '60' }), answer(500), answer(503)]) {
    await assert.rejects(runMain({ [STRANGER]: res }), /answered/);
  }
  await assert.rejects(runMain({ get [STRANGER]() { throw new TypeError('fetch failed'); } }), /fetch failed/);
});

test('a failed read of the clonometer ledger itself still fails the refresh', async () => {
  for (const res of [answer(301), answer(403), answer(451), answer(200, {}, async () => { throw new SyntaxError('bad'); })]) {
    await assert.rejects(runMain({ [RAW(REPO)]: res }));
  }
});

test('the site workflow refreshes the numbers every 6 hours and before every upload to Pages', () => {
  const yml = require('node:fs').readFileSync(require('node:path').join(__dirname, '..', '..', '.github', 'workflows', 'site.yml'), 'utf8');
  const cron = yml.match(/cron:\s*"([^"]+)"/);
  assert.ok(cron, 'site.yml has no schedule');
  assert.strictEqual(cron[1].split(/\s+/)[1], '*/6');
  assert.match(yml, /workflow_dispatch:/);
  const refresh = yml.indexOf('run: node site/refresh-metrics.js');
  assert.ok(refresh > 0, 'site.yml never runs the refresh');
  assert.ok(refresh < yml.indexOf('upload-pages-artifact'), 'the refresh must run before the Pages upload');
});

test('a failed social preview draw still deploys, then turns the run red', () => {
  const yml = require('node:fs').readFileSync(require('node:path').join(__dirname, '..', '..', '.github', 'workflows', 'site.yml'), 'utf8');
  const draw = yml.slice(yml.indexOf('- name: draw the social preview'));
  assert.match(draw, /^- name: draw the social preview\n\s+id: preview\n\s+continue-on-error: true\n/);
  const fail = yml.indexOf("if: steps.preview.outcome == 'failure'");
  assert.ok(fail > yml.indexOf('deploy-pages@'), 'the run must fail only after the deploy');
  assert.match(yml.slice(fail), /^[^\n]*\n\s+run: \|\n[^\n]*\n\s+exit 1\n/);
});

test('a counter that stopped updating fails the run instead of passing as fresh', async () => {
  const at = (updated) => world({ [RAW(REPO)]: { total: 2853, updated, window: { count: 527 } } }).get;
  await build(at(DAYS_AGO(3)), NOW, {});                       // 3 days old is still fine
  await assert.rejects(build(at(DAYS_AGO(4)), NOW, {}), /stale/);
  await assert.rejects(build(at(undefined), NOW, {}), /stale|updated/);
  await assert.rejects(build(at('not a day'), NOW, {}), /stale|updated/);
});

test('a numbers file with a huge total, another repository name or schema 2 is skipped and named, a genuine one counts', async () => {
  const warned = [];
  const orig = console.warn; console.warn = (m) => warned.push(m);
  try {
    const m = await build(world({
      [RAW('one')]: { schema: 1, repo: `${OWNER}/one`, total: 900000000, window: { count: 3 } },
      [RAW('two')]: { schema: 1, repo: 'someone/else', total: 11, window: { count: 0 } },
      [RAW('Elsewhere', 'stranger')]: { schema: 2, repo: 'stranger/Elsewhere', total: 40, window: { count: 9 } },
    }).get, NOW, {});
    assert.strictEqual(m.totalCounted.clones, 2853);
    assert.strictEqual(m.totalCounted.repos, 1);
    for (const n of ['one', 'two', 'Elsewhere']) assert.ok(warned.some((w) => w.includes(n)), n);
  } finally { console.warn = orig; }
  const ok = await build(world({ [RAW('one')]: { schema: 1, repo: `${OWNER}/one`, metric: 'clones', total: 100, total_short: '100', window: { days: 14, count: 3, uniques: 1 } } }).get, NOW, {});
  assert.strictEqual(ok.totalCounted.clones, 2853 + 100 + 11 + 40);
});
