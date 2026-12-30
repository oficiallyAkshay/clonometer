#!/usr/bin/env node
// Reads a dumped page and exits 1 when the reel digits differ from the all-time count in the footer.
// Takes the html file; finds the reels in data-reels and the count in data-count (the card) or in the footer's lifetime figure (the page).
'use strict';
function read(html) {
  const reels = (/\bdata-reels="(\d*)"/.exec(html) || [])[1] || '';
  let count = (/\bdata-count="([^"]*)"/.exec(html) || [])[1];
  if (count === undefined) count = (/data-k="lifetime"[^>]*>([^<]*)</.exec(html) || [])[1] || '';
  return { reels, count: count.trim() };
}
// the footer shows exact below 10,000 and then 12.3k style; the reels hold seven digits
function same(reels, count) {
  if (!reels || !count) return false;
  const n = Number(reels);
  const m = /^([\d,]+(?:\.\d)?)([kMB]?)$/.exec(count);
  if (!m) return false;
  const mult = { '': 1, k: 1e3, M: 1e6, B: 1e9 }[m[2]];
  const v = Number(m[1].replace(/,/g, ''));
  return mult === 1 ? v === n : Math.abs(v * mult - n) < mult / 20 + 1e-6;
}
function check(html) {
  const { reels, count } = read(html);
  return { ok: same(reels, count), reels, count };
}
module.exports = { check, same, read };
if (require.main === module) {
  const r = check(require('fs').readFileSync(process.argv[2], 'utf8'));
  if (!r.ok) { console.error('reels "' + r.reels + '" differ from the footer count "' + r.count + '"'); process.exit(1); }
  console.log('reels ' + r.reels + ' match the footer count ' + r.count);
}
