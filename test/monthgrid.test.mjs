// Month grid math checks for web/monthgrid.js: node --test test/monthgrid.test.mjs
// First written by a local model (Qwen4-35B-A3B on the DGX Spark) from the spec alone, without the code;
// the hand-worked calendars were then corrected against node's own dates.
// Calendar facts (getUTCDay, checked with node): 2026-09-01 Tue, 2026-09-30 Wed, 2026-11-01 Sun,
// 2026-11-02 Mon, 2026-11-26 Thu (Thanksgiving), 2026-11-30 Mon, 2026-12-01 Tue, 2026-12-31 Thu.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync, existsSync } from 'node:fs';
import { compound, monthsOf, weekRows, monthModel } from '../web/monthgrid.js';
import { dailyFrom, dayIndices, monthlyReturns } from '../web/analytics.js';

const near = (a, b, eps = 1e-12) => assert.ok(Math.abs(a - b) <= eps, `${a} vs ${b}`);

// ---------- compound ----------
test('compound: the product of (1 + r) over the finite entries, minus 1', () => {
  near(compound([0.01, 0.02]), 1.01 * 1.02 - 1);   // 1.0101 for 1% then 2%
  near(compound([0.1, -0.05, 0.02]), 1.1 * 0.95 * 1.02 - 1);
  near(compound([0]), 0);                          // a flat day
  near(compound([0.05]), 0.05);                    // one entry: the entry itself
});

test('compound: non-finite entries are skipped; none finite gives null', () => {
  near(compound([null, 0.01, undefined, NaN, Infinity, '0.02', -0.01]), 1.01 * 0.99 - 1);
  assert.equal(compound([]), null);
  assert.equal(compound([null, undefined, NaN, Infinity, -Infinity, '0.01']), null);
});

// ---------- monthsOf ----------
test('monthsOf: the distinct months in sorted order, duplicates collapsed; [] gives []', () => {
  assert.deepEqual(monthsOf(['2026-11-30', '2026-09-01', '2026-11-02', '2026-09-28']), ['2026-09', '2026-11']);
  assert.deepEqual(monthsOf(['2026-12-01', '2026-12-25', '2026-12-31']), ['2026-12']);
  assert.deepEqual(monthsOf([]), []);
});

// ---------- weekRows ----------
test('weekRows: September 2026 starts on a Tuesday and ends on a Wednesday', () => {
  const rows = weekRows('2026-09');
  assert.equal(rows.length, 5);
  assert.deepEqual(rows[0], [null, '2026-09-01', '2026-09-02', '2026-09-03', '2026-09-04']);
  assert.deepEqual(rows[4], ['2026-09-28', '2026-09-29', '2026-09-30', null, null]);
});

test('weekRows: a month that starts on a Sunday starts with the next Monday; no row is all null', () => {
  const rows = weekRows('2026-11');
  assert.equal(rows.length, 5);
  assert.deepEqual(rows[0], ['2026-11-02', '2026-11-03', '2026-11-04', '2026-11-05', '2026-11-06']);
  assert.deepEqual(rows[3], ['2026-11-23', '2026-11-24', '2026-11-25', '2026-11-26', '2026-11-27']);
  assert.deepEqual(rows[4], ['2026-11-30', null, null, null, null]);
});

test('weekRows: the next month never leaks in (Fri 2027-01-01 is null in December)', () => {
  const rows = weekRows('2026-12');
  assert.equal(rows.length, 5);
  assert.deepEqual(rows[0], [null, '2026-12-01', '2026-12-02', '2026-12-03', '2026-12-04']);
  assert.deepEqual(rows[4], ['2026-12-28', '2026-12-29', '2026-12-30', '2026-12-31', null]);
});

test('weekRows: invariants for any month — no all-null row, no weekend, each weekday appears exactly once', () => {
  for (const ym of ['2026-09', '2026-10', '2026-11', '2026-12', '2027-01']) {
    const rows = weekRows(ym);
    assert.ok(rows.length > 0, ym);
    for (const r of rows) {
      assert.equal(r.length, 5);
      assert.ok(r.some(x => x !== null), 'a row exists only with at least one non-null entry');
      for (const e of r) if (e !== null) assert.match(e, /^20\d\d-(0[1-9]|1[0-2])-(\d\d)$/);
    }
    const ymds = rows.flat().filter(Boolean);
    assert.equal(new Set(ymds).size, ymds.length, 'no date twice');
    for (const d of ymds) assert.equal(new Date(`${d}T12:00:00Z`).getUTCDay() % 6 !== 0, true, `${d} is not a weekend`);
    assert.deepEqual([...ymds].sort(), ymds, 'rows are in date order');
    // every weekday of the month appears exactly once: the dates are exactly the month's weekdays
    const weekdays = [];
    const [yy, mm] = ym.split('-').map(Number);
    for (let day = 1; day <= 31; day++) {
      const dt = new Date(Date.UTC(yy, mm - 1, day));
      if (dt.getUTCMonth() !== mm - 1) break;
      if (dt.getUTCDay() % 6 !== 0) weekdays.push(`${ym}-${String(day).padStart(2, '0')}`);
    }
    assert.deepEqual(ymds, weekdays, ym);
  }
});

// ---------- monthModel: a hand-made September ----------
// Row 1 (Sept 1-4, Tue-Fri) and row 2 (Sept 7-11, Mon-Fri).
//   09-01 club +1%  spy +2%   total +1.1%   behind by 1 pt
//   09-02 club +2%  spy null  (total missing: club used)
//   09-08 club +4%  spy +1%   total +4.1%   ahead by 3 pts, a dividend
//   09-09 club -1%  spy -2%                 ahead by 1 pt
const SEPT_DAYS = [
  { ymd: '2026-09-01', club: 0.01, spy: 0.02, total: 0.011 },
  { ymd: '2026-09-02', club: 0.02, spy: null },
  { ymd: '2026-09-08', club: 0.04, spy: 0.01, total: 0.041, div: true },
  { ymd: '2026-09-09', club: -0.01, spy: -0.02 },
];
const kinds = m => m.rows.map(r => r.cells.map(c => c.kind).join(','));

test('monthModel: one row per weekRows row; days from other months are left out', () => {
  const m = monthModel('2026-09', [...SEPT_DAYS, { ymd: '2026-10-01', club: 0.9 }]);
  assert.equal(m.ym, '2026-09');
  assert.equal(m.rows.length, weekRows('2026-09').length);
  assert.equal(m.n, 4);
  assert.deepEqual(kinds(m)[0], 'out,day,day,gap,gap');
});

test('monthModel: a cell is { ymd, kind, day, events }; events from opts.events, else []', () => {
  const m = monthModel('2026-09', SEPT_DAYS, { events: { '2026-09-02': ['MU earnings'], '2026-10-01': ['x'] } });
  const c = m.rows[0].cells;
  assert.deepEqual(Object.keys(c[1]).sort(), ['day', 'events', 'kind', 'ymd']);
  assert.equal(c[0].kind, 'out'); assert.equal(c[0].ymd, null); assert.equal(c[0].day, null); assert.deepEqual(c[0].events, []);
  assert.equal(c[1].day, SEPT_DAYS[0]); assert.deepEqual(c[1].events, []);
  assert.deepEqual(c[2].events, ['MU earnings']);
  assert.equal(c[3].day, null, 'a gap has no day');
});

test('monthModel: kinds, in order: day, closed, before, future, gap', () => {
  const days = [{ ymd: '2026-09-02', club: 0.01 }, { ymd: '2026-09-08', club: 0.01 }, { ymd: '2026-09-11', club: 0.01 }];
  const m = monthModel('2026-09', days, { holidays: ['2026-09-02', '2026-09-07', '2026-09-21'], firstYmd: '2026-09-03', lastYmd: '2026-09-11' });
  assert.deepEqual(kinds(m), [
    'out,before,day,gap,gap',        // 09-01 before firstYmd; 09-02 saved, so a day though a holiday; 09-03 is firstYmd, not before
    'closed,day,gap,gap,day',        // 09-07 a holiday; 09-11 the newest saved day
    'future,future,future,future,future',
    'closed,future,future,future,future',   // a holiday after the newest day is still closed
    'future,future,future,out,out',
  ]);
});

test('monthModel: without firstYmd or lastYmd, no cell is before or future', () => {
  const ks = kinds(monthModel('2026-09', SEPT_DAYS)).join(',');
  assert.ok(!/before|future/.test(ks), ks);
});

test('monthModel: week figures compound their days; the S&P 500 is null when a day lacks it', () => {
  const m = monthModel('2026-09', SEPT_DAYS);
  const [w1, w2, w3] = m.rows;
  assert.equal(w1.n, 2);
  near(w1.club, 1.01 * 1.02 - 1);
  near(w1.total, 1.011 * 1.02 - 1);      // 09-02 has no total: its club stands in
  assert.equal(w1.spy, null, '09-02 has no S&P 500 day');
  assert.equal(w2.n, 2);
  near(w2.club, 1.04 * 0.99 - 1);
  near(w2.total, 1.041 * 0.99 - 1);
  near(w2.spy, 1.01 * 0.98 - 1);
  assert.equal(w3.n, 0);
  assert.equal(w3.club, null); assert.equal(w3.total, null); assert.equal(w3.spy, null);
});

test('monthModel: the month compounds every day, and equals the weeks chained', () => {
  const m = monthModel('2026-09', SEPT_DAYS);
  assert.equal(m.n, 4);
  near(m.club, 1.01 * 1.02 * 1.04 * 0.99 - 1);
  near(m.club, (1 + m.rows[0].club) * (1 + m.rows[1].club) - 1);
  near(m.total, (1 + m.rows[0].total) * (1 + m.rows[1].total) - 1);
  assert.equal(m.spy, null, 'one day without the S&P 500 leaves the month without it');
  const full = monthModel('2026-09', SEPT_DAYS.filter(d => d.spy !== null));
  near(full.spy, 1.02 * 1.01 * 0.98 - 1);
});

test('monthModel: beat counts days at least 0.00005 ahead, among days with an S&P 500 figure', () => {
  const m = monthModel('2026-09', [
    { ymd: '2026-09-01', club: 0.01, spy: 0.02 },     // behind
    { ymd: '2026-09-02', club: 0.03, spy: 0.01 },     // ahead
    { ymd: '2026-09-03', club: 0.01004, spy: 0.01 },  // 0.00004 ahead: level, not ahead
    { ymd: '2026-09-04', club: 0.01006, spy: 0.01 },  // 0.00006 ahead: ahead
    { ymd: '2026-09-08', club: 0.01, spy: null },     // not compared
  ]);
  assert.equal(m.compared, 4);
  assert.equal(m.beat, 2);
});

test('monthModel: an empty month — no day, every row n 0, spy null everywhere', () => {
  const m = monthModel('2026-09', []);
  assert.equal(m.n, 0);
  assert.equal(m.club, null); assert.equal(m.total, null); assert.equal(m.spy, null);
  assert.equal(m.live, false);
  assert.equal(m.beat, 0); assert.equal(m.compared, 0);
  for (const r of m.rows) {
    assert.equal(r.n, 0);
    assert.equal(r.club, null); assert.equal(r.total, null); assert.equal(r.spy, null);
  }
});

test('monthModel: live is true when any day has live === true, false otherwise', () => {
  assert.equal(monthModel('2026-09', SEPT_DAYS).live, false);
  assert.equal(monthModel('2026-09', [{ ...SEPT_DAYS[0], live: false }, { ...SEPT_DAYS[2], live: true }]).live, true);
  assert.equal(monthModel('2026-09', []).live, false);
});

// The grid's month figures must be Performance's month-by-month bars (analytics.js monthlyReturns, from the
// levels), with and without dividends, on the built payload: the same days in, the same months out.
test('monthModel on the built payload: each month matches Performance month by month', { skip: !existsSync(new URL('../web/data/portfolio.json', import.meta.url)) }, () => {
  const P = JSON.parse(readFileSync(new URL('../web/data/portfolio.json', import.meta.url)));
  const D = dailyFrom(P);
  const days = dayIndices(D.dates).map(i => {
    const div = Object.values(D.divContrib || {}).reduce((a, v) => a + (Number(v[i]) || 0), 0);
    return { ymd: D.dates[i], club: D.ret[i], total: D.ret[i] + div, spy: null };
  });
  const price = monthlyReturns(D.dates, D.level), withDiv = monthlyReturns(D.dates, D.levelTotal);
  assert.deepEqual(monthsOf(days.map(d => d.ymd)), price.map(x => x.month));
  for (const [k, x] of price.entries()) {
    const m = monthModel(x.month, days);
    near(m.club, x.ret, 1e-6);
    near(m.total, withDiv[k].ret, 1e-6);
  }
});
