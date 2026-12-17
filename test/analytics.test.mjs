// Math checks for web/analytics.js: node --test test/analytics.test.mjs
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync, existsSync } from 'node:fs';
import {
  startIndex, rangeStart, rebase, returnsOf, mean, stdev, annualVol, rollingVol, correlation, betaOf, drawdown,
  closeMaps, alignedReturns, corrMatrix, corrOrder, basketReturns, linkedContrib, whatIf, cone, probBelow, normCdf,
  incomeByMonth, concentration, monthGrid, monthlyReturns, dailyFrom, DAY,
  dayIndex, dayIndices, dayBreakdown, breadth, groupRows, rankAmong, ordinal, streak, dayReturns, weekRows, dailyFromHistory,
} from '../web/analytics.js';

const near = (a, b, eps = 1e-9) => assert.ok(Math.abs(a - b) <= eps, `${a} vs ${b}`);

test('range start: the base is the last point at or before the start, never fewer than 2 points', () => {
  const ts = [0, 10, 20, 30, 40];
  assert.equal(startIndex(ts, null), 0);
  assert.equal(startIndex(ts, 20), 2);
  assert.equal(startIndex(ts, 25), 2);
  assert.equal(startIndex(ts, -5), 0);
  assert.equal(startIndex(ts, 99), 3);
  assert.equal(rangeStart('1w', 100 * DAY, 0), 93 * DAY);
  assert.equal(rangeStart('1y', 100 * DAY, 50 * DAY), 50 * DAY);   // never before the first point
  assert.equal(rangeStart('since', 100 * DAY, 7), 7);
});

test('rebase and returns', () => {
  assert.deepEqual(rebase([1, 1.1, 0.99], 1).map(x => +x.toFixed(10)), [-0.0909090909, 0, -0.1]);
  const r = returnsOf([100, 110, 99]);
  near(r[0], 0.1); near(r[1], -0.1);
});

test('sample standard deviation, annualised volatility and the rolling window', () => {
  near(mean([1, 2, 3, 4]), 2.5);
  near(stdev([2, 4, 4, 4, 5, 5, 7, 9]), Math.sqrt(32 / 7));
  near(annualVol([0.01, -0.01, 0.01, -0.01]), stdev([0.01, -0.01, 0.01, -0.01]) * Math.sqrt(252));
  const rv = rollingVol([0.01, -0.01, 0.02, 0, 0.01], 3);
  assert.equal(rv[0], null); assert.equal(rv[1], null);
  near(rv[2], annualVol([0.01, -0.01, 0.02]));
  near(rv[4], annualVol([0.02, 0, 0.01]));
  assert.ok(Number.isNaN(stdev([1])));
});

test('correlation and beta recover a known linear relation', () => {
  const x = [0.01, -0.02, 0.015, 0.003, -0.007, 0.012];
  const y = x.map(v => 1.5 * v + 0.001);
  near(correlation(x, y), 1, 1e-12);
  near(betaOf(x, y), 1.5, 1e-12);
  near(correlation(x, x.map(v => -v)), -1, 1e-12);
  assert.ok(Number.isNaN(correlation([1, 1, 1], [1, 2, 3])));
});

test('drawdown: deepest fall from a running peak, and when it was recovered', () => {
  const d = drawdown([1, 1.2, 0.9, 1.0, 1.25, 1.1]);
  near(d.max, 0.9 / 1.2 - 1);
  assert.equal(d.peakI, 1); assert.equal(d.troughI, 2); assert.equal(d.recoveredI, 4);
  near(d.current, 1.1 / 1.25 - 1);
  const never = drawdown([1, 0.8, 0.9]);
  assert.equal(never.recoveredI, -1);
  assert.equal(drawdown([1, 1.1, 1.2]).max, 0);
});

test('aligned returns use only dates where every symbol has a close', () => {
  const m = closeMaps({
    A: { closes: [{ date: '2026-01-01', close: 10 }, { date: '2026-01-02', close: 11 }, { date: '2026-01-05', close: 12.1 }] },
    B: { closes: [{ date: '2026-01-01', close: 20 }, { date: '2026-01-05', close: 22 }] },
  });
  const a = alignedReturns(m, ['A', 'B']);
  assert.deepEqual(a.dates, ['2026-01-05']);
  near(a.rets.A[0], 0.21); near(a.rets.B[0], 0.1);
  const later = alignedReturns(m, ['A'], '2026-01-05');   // anchored on the close before the start
  assert.deepEqual(later.dates, ['2026-01-05']); near(later.rets.A[0], 0.1);
});

test('correlation matrix is symmetric with ones on the diagonal; ordering keeps a full permutation', () => {
  const rets = { A: [0.01, 0.02, -0.01, 0.0], B: [0.011, 0.019, -0.012, 0.001], C: [-0.01, 0.0, 0.02, -0.01] };
  const M = corrMatrix(rets, ['A', 'B', 'C']);
  for (let i = 0; i < 3; i++) { near(M[i][i], 1); for (let j = 0; j < 3; j++) near(M[i][j], M[j][i]); }
  assert.ok(M[0][1] > 0.95 && M[0][2] < 0);
  const o = corrOrder(['A', 'B', 'C'], M);
  assert.deepEqual([...o].sort(), [0, 1, 2]);
  assert.equal(Math.abs(o.indexOf(0) - o.indexOf(1)), 1);   // A and B sit together
});

test('a fixed-weight basket return is the weighted mean each day', () => {
  const r = basketReturns({ A: [0.1, -0.1], B: [0, 0.2] }, { A: 3, B: 1 });
  near(r[0], 0.075); near(r[1], -0.025);
});

test('linked contributions add up to the compound return of the window', () => {
  // two holdings, three days; contributions split each day's return exactly
  const ret = [0, 0.1, -0.05, 0.02];
  const contrib = { A: [0, 0.06, -0.07, 0.01], B: [0, 0.04, 0.02, 0.01] };
  const L = linkedContrib(ret, contrib, 0, 3);
  near(L.total, 1.1 * 0.95 * 1.02 - 1);
  near(L.bySymbol.A + L.bySymbol.B, L.total, 1e-12);
  // day 2 is scaled by day 1's growth
  near(L.bySymbol.A, 0.06 + -0.07 * 1.1 + 0.01 * 1.1 * 0.95);
  const sub = linkedContrib(ret, contrib, 1, 3);
  near(sub.bySymbol.A + sub.bySymbol.B, 0.95 * 1.02 - 1, 1e-12);
});

test('attribution on the built payload adds up to the daily chain, for every window', () => {
  const p = new URL('../web/data/portfolio.json', import.meta.url);
  if (!existsSync(p)) return;
  const d = JSON.parse(readFileSync(p, 'utf8')).daily;
  if (!d) return;
  const n = d.ret.length - 1;
  for (const [i0, i1] of [[0, n], [Math.floor(n / 2), n], [1, 5]]) {
    const L = linkedContrib(d.ret, d.contrib, i0, i1);
    const sum = Object.values(L.bySymbol).reduce((a, b) => a + b, 0);
    near(sum, L.total, 1e-7);
    near(L.total, (1 + d.twr[i1]) / (1 + d.twr[i0]) - 1, 1e-6);
  }
});

test('what-if: beta times the market move, and the spread of similar days', () => {
  const w = whatIf(1.35, -0.02, [-0.03, 0.01, -0.025, -0.02], [-0.021, 0.01, -0.018, -0.05], 0.005);
  near(w.est, -0.027);
  assert.equal(w.n, 2); near(w.lo, -0.03); near(w.hi, -0.025);
  assert.equal(whatIf(NaN, 0.01).est, null);
});

test('projection cone: lognormal percentiles, median below the mean, ordered bands', () => {
  const c = cone(0.10, 0.20, 1);
  near(c.p50, Math.exp(Math.log(1.1) - 0.02) - 1, 1e-12);
  assert.ok(c.p05 < c.p25 && c.p25 < c.p50 && c.p50 < c.p75 && c.p75 < c.p95);
  assert.ok(c.p50 < 0.10);                              // volatility drag: the median trails the mean
  near(cone(0.1, 0.2, 0).p95, 0, 1e-12);                // no time, no spread
  near(normCdf(0), 0.5, 1e-7); near(normCdf(1.6449), 0.95, 1e-4); near(normCdf(-1.2816), 0.10, 1e-4);
  near(probBelow(0.10, 0.20, 1, c.p10), 0.10, 1e-4);
});

test('income by month uses the pay date, or the ex-date when none is listed', () => {
  const m = incomeByMonth([{ ex_date: '2026-10-14', pay_date: '2026-10-29', amount: '2.5' }, { ex_date: '2026-10-26', pay_date: null, amount: '1' },
    { ex_date: '2026-10-30', pay_date: '2026-11-03', amount: '4' }]);
  assert.deepEqual(m, [{ month: '2026-10', amount: 3.5 }, { month: '2026-11', amount: 4 }]);
});

test('concentration: top-n, Herfindahl and effective number of holdings', () => {
  const c = concentration([0.4, 0.3, 0.2, 0.1], 2);
  near(c.topN, 0.7); near(c.hhi, 0.3); near(c.effective, 1 / 0.3);
  near(concentration([0.25, 0.25, 0.25, 0.25]).effective, 4);
});

test('month grid starts on Sunday and pads to whole weeks', () => {
  const g = monthGrid(2026, 11);   // December 2026 starts on a Tuesday
  assert.deepEqual(g[0].slice(0, 3), [null, null, '2026-12-01']);
  assert.ok(g.every(w => w.length === 7));
  assert.equal(g.flat().filter(Boolean).length, 31);
});

test('monthly returns chain from month-end to month-end', () => {
  const m = monthlyReturns(['2026-09-22', '2026-09-30', '2026-10-15', '2026-10-31', '2026-11-03'], [1, 1.1, 1.21, 0.99, 1.0]);
  near(m[0].ret, 0.1); near(m[1].ret, 0.99 / 1.1 - 1); near(m[2].ret, 1 / 0.99 - 1);
  assert.equal(m[2].partial, true);
});

test('dailyFrom appends a live point that agrees with the headline return', () => {
  const payload = { daily: { dates: ['a', 'b'], ts: ['2026-09-22T13:45:00Z', '2026-09-22T20:00:00Z'], twr: [0, 0.01], twr_total: [0, 0.011], ret: [0, 0.01], value: ['100', '101'] } };
  const d = dailyFrom(payload, { t: Date.parse('2026-09-23T15:00:00Z'), twr: 0.0201, value: 102 });
  assert.equal(d.t.length, 3); near(d.ret[2], 1.0201 / 1.01 - 1); near(d.level[2], 1.0201); assert.equal(d.live, true);
  assert.equal(dailyFrom({ daily: null }), null);
});

import { marketSplit, corrClusters } from '../web/analytics.js';

test('market part and own part add up to the return', () => {
  const s = marketSplit(-0.10, 3, -0.064);
  near(s.market, -0.192); near(s.own, 0.092); near(s.market + s.own, -0.10);
  assert.equal(marketSplit(0.1, NaN, 0.01), null);
});

test('moves-together groups merge only above the threshold, by average correlation', () => {
  // A, B, C move together; D and E together; F alone
  const M = [
    [1, .8, .7, .1, .0, .2],
    [.8, 1, .75, .0, .1, .1],
    [.7, .75, 1, .1, .1, .0],
    [.1, .0, .1, 1, .6, .1],
    [.0, .1, .1, .6, 1, .2],
    [.2, .1, .0, .1, .2, 1],
  ];
  const g = corrClusters(M, 0.5);
  assert.deepEqual(g.map(x => x.members), [[0, 1, 2], [3, 4], [5]]);
  near(g[0].avg, (0.8 + 0.7 + 0.75) / 3);
  assert.equal(g[2].avg, null);
  assert.equal(corrClusters(M, 0.95).every(x => x.members.length === 1), true);
});

// ---------- one contribution figure on every page (local-model UI audit, Dec 10, 2026) ----------
import { sinceContrib } from '../web/analytics.js';
test('contribution since Sept 22 includes dividends and adds up to the club return with dividends', () => {
  if (!existsSync(new URL('../web/data/portfolio.json', import.meta.url))) return;
  const P = JSON.parse(readFileSync(new URL('../web/data/portfolio.json', import.meta.url), 'utf8'));
  const D = dailyFrom(P);
  const c = sinceContrib(D);
  const iEnd = D.ret.length - 1;
  const sum = Object.values(c).reduce((a, x) => a + x, 0);
  near(sum, D.levelTotal[iEnd] - 1, 0.0002);
  // a holding that paid a dividend: its figure is price part + dividend part
  const L = linkedContrib(D.ret, D.contrib, 0, iEnd, D.divContrib);
  const payer = Object.keys(L.dividends).find(s => L.dividends[s] > 0);
  near(c[payer], L.bySymbol[payer] + L.dividends[payer]);
  assert.deepEqual(sinceContrib(null), {});
});

test('corrOrder: NaN correlations (no variance, too few closes) rank last instead of throwing', () => {
  const syms = ['A', 'B', 'C', 'D'];
  const M = syms.map((a, i) => syms.map((b, j) => (i === j ? 1 : NaN)));
  const order = corrOrder(syms, M);
  assert.deepEqual([...order].sort(), [0, 1, 2, 3]);
  const M2 = [[1, 0.9, NaN, 0.1], [0.9, 1, NaN, 0.2], [NaN, NaN, 1, NaN], [0.1, 0.2, NaN, 1]];
  const o2 = corrOrder(syms, M2);
  assert.deepEqual([...o2].sort(), [0, 1, 2, 3]);
  assert.equal(o2.at(-1), 2, 'the symbol with no correlations comes last');
});

test('alignedReturns: a window with no close in it is empty, not the whole history', () => {
  const maps = closeMaps({ A: { closes: [{ date: '2026-01-02', close: 10 }, { date: '2026-01-05', close: 11 }] }, B: { closes: [{ date: '2026-01-02', close: 5 }, { date: '2026-01-05', close: 5.5 }] } });
  const r = alignedReturns(maps, ['A', 'B'], '2026-06-01');
  assert.deepEqual(r.dates, []);
  assert.deepEqual(r.rets, { A: [], B: [] });
  assert.equal(alignedReturns(maps, ['A', 'B'], '2026-01-01').dates.length, 1);
});

// ---------- one day (day.html) ----------
// A small daily series: statement, the Sept 22 close, then two days. A holds 60% and B 40% at the start;
// on Sept 24 the club buys C with 10 of new money (flow), and B goes ex-dividend.
const dayD = () => ({
  dates: ['2026-09-22', '2026-09-22', '2026-09-23', '2026-09-24'],
  t: [0, 1, 2, 3],
  ret: [0, 0.01, -0.02, 0.005],
  value: [100, 101, 98.98, 109.4749],
  flow: [0, 0, 0, 10],
  contrib: { A: [0, 0.012, -0.006, 0.004], B: [0, -0.002, -0.014, -0.001], C: [0, 0, 0, 0.002] },
  divContrib: { B: [0, 0, 0, 0.0005] },
  weight: { A: [0.6, 0.6059, 0.6, 0.55], B: [0.4, 0.3941, 0.4, 0.36], C: [0, 0, 0, 0.09] },
});

test('dayIndex: Sept 22 is day 1 (statement to close), a date with no point falls back to the day before', () => {
  const { dates } = dayD();
  assert.equal(dayIndex(dates, '2026-09-22'), 1);
  assert.equal(dayIndex(dates, '2026-09-23'), 2);
  assert.equal(dayIndex(dates, '2026-09-26'), 3);   // a Saturday: the Friday before
  assert.equal(dayIndex(dates, '2026-01-01'), 1);   // before the first day: the first day
  assert.equal(dayIndex(['2026-09-22'], '2026-09-22'), -1);
  assert.deepEqual(dayIndices(dates), [1, 2, 3]);
  assert.deepEqual(dayIndices(['2026-09-22', '2026-09-22', '2026-09-23', '2026-09-23']), [1, 3], 'one index per date: its last point');
});

test('dayBreakdown: contributions add up to the day exactly, dollars on the money at work, moves from closes', () => {
  const D = dayD();
  const closes = new Map([['A', new Map([['2026-09-23', 50], ['2026-09-24', 50.4]])]]);
  const b = dayBreakdown(D, 3, closes);
  near(b.rows.reduce((a, r) => a + r.contrib, 0), D.ret[3]);
  near(b.rows.reduce((a, r) => a + r.total, 0), b.total);
  near(b.total, 0.0055);
  near(b.div, 0.0005);
  near(b.base, 108.98);                     // previous value + the money the trade moved in
  near(b.dollars, 0.0055 * 108.98);
  near(b.valueEnd, 108.98 * 1.005);
  assert.deepEqual(b.rows.map(r => r.symbol), ['A', 'C', 'B']);
  near(b.rows[0].move, 0.008);              // A: from its closes
  near(b.rows[2].move, -0.001 / 0.4);       // B: no closes, contribution / weight at the start
  assert.equal(b.rows[1].move, null, 'C was not held at the start and has no closes');
  near(b.rows[1].w1, 0.09);
  // Sept 22 runs from the statement: never from closes (there is no Sept 21 close in the series)
  const s22 = dayBreakdown(D, 1, closes);
  near(s22.rows.find(r => r.symbol === 'A').move, 0.012 / 0.6);
  assert.equal(dayBreakdown(D, 0), null);
  assert.equal(dayBreakdown(D, 9), null);
  assert.equal(dayBreakdown({ ...D, value: null }, 2).dollars, null, 'percent-only: no dollars');
});

test('breadth counts the holdings held at the start; groupRows sums by a key', () => {
  const rows = [{ symbol: 'A', w0: 0.5, move: 0.01, total: 0.005 }, { symbol: 'B', w0: 0.3, move: -0.02, total: -0.006 },
    { symbol: 'C', w0: 0.2, move: 0, total: 0 }, { symbol: 'D', w0: 0, move: null, total: 0.001 }];
  assert.deepEqual(breadth(rows), { up: 1, down: 1, flat: 1, n: 3 });
  const g = groupRows(rows, r => (r.symbol < 'C' ? 'x' : 'y'));
  assert.deepEqual(g.map(x => [x.key, +x.value.toFixed(6), x.n]), [['y', 0.001, 2], ['x', -0.001, 2]]);
  near(g[1].w0, 0.8);
});

test('rankAmong, ordinal and streak', () => {
  const v = [0, 0.01, -0.02, 0.03, 0.01, -0.01];
  const days = [1, 2, 3, 4, 5];
  assert.deepEqual(rankAmong(v, days, 3), { rank: 1, of: 5, fromTop: 1, fromBottom: 5 });
  assert.deepEqual(rankAmong(v, days, 2), { rank: 5, of: 5, fromTop: 5, fromBottom: 1 });
  assert.equal(rankAmong(v, days, 4).rank, 2, 'a tie shares the better rank');
  assert.equal(rankAmong(v, days, 0), null);
  assert.deepEqual([1, 2, 3, 4, 11, 12, 13, 21, 22, 103, 111].map(ordinal), ['1st', '2nd', '3rd', '4th', '11th', '12th', '13th', '21st', '22nd', '103rd', '111th']);
  assert.equal(streak(days, 5, k => v[k] < 0), 1);
  assert.equal(streak(days, 4, k => v[k] > 0), 2);
  assert.equal(streak(days, 2, k => v[k] > 0), 0);
  assert.deepEqual(dayReturns([1, 1.1, 0, 1.21]).map(x => (x === null ? null : +x.toFixed(6))), [null, 0.1, null, null]);
});

test('weekRows: Monday to Friday weeks covering the range', () => {
  const w = weekRows('2026-09-22', '2026-10-05');
  assert.deepEqual(w.map(x => x.monday), ['2026-09-21', '2026-09-28', '2026-10-05']);
  assert.deepEqual(w[0].days, ['2026-09-21', '2026-09-22', '2026-09-23', '2026-09-24', '2026-09-25']);
  assert.deepEqual(weekRows('2026-10-05', '2026-09-22'), []);
});

test('dailyFromHistory: closing snapshots chained from the statement; a gap gives no day return', () => {
  const H = [
    { date: '2026-09-22', kind: 'statement', as_of_utc: '2026-09-22T13:45:00Z', twr: '0' },
    { date: '2026-09-22', kind: 'close', as_of_utc: '2026-09-22T20:01:00Z', twr: '0.01' },
    { date: '2026-09-23', kind: 'intraday', as_of_utc: '2026-09-23T15:00:00Z', twr: '0.5' },
    { date: '2026-09-23', kind: 'close', as_of_utc: '2026-09-23T20:01:00Z', twr: '0.0302' },
    { date: '2026-09-23', kind: 'close', as_of_utc: '2026-09-23T20:05:00Z', twr: '0.0302' },
    { date: '2026-09-25', kind: 'close', as_of_utc: '2026-09-25T20:01:00Z', twr: '0.04' },
  ];
  const d = dailyFromHistory(H, ['2026-09-22', '2026-09-23', '2026-09-24', '2026-09-25']);
  assert.deepEqual(d.dates, ['2026-09-22', '2026-09-22', '2026-09-23', '2026-09-25']);
  near(d.ret[1], 0.01); near(d.ret[2], 0.02);
  assert.equal(d.ret[3], null, 'no saved close on Sept 24');
  assert.equal(dailyFromHistory(H.slice(0, 1)), null);
});
