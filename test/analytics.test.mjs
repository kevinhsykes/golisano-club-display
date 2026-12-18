// Math checks for web/analytics.js: node --test test/analytics.test.mjs
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync, existsSync } from 'node:fs';
import {
  startIndex, rangeStart, rebase, returnsOf, mean, stdev, annualVol, rollingVol, correlation, betaOf, drawdown,
  closeMaps, alignedReturns, corrMatrix, corrOrder, basketReturns, linkedContrib, whatIf, cone, probBelow, normCdf,
  incomeByMonth, concentration, monthGrid, monthlyReturns, dailyFrom, dayRows, rankDays, prevTradingDay, DAY,
  dayIndices, dayIndex, dayBreakdown, liveDayOk, withoutLive, spyExDividendDay, spyPrevMatches,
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

// Files fetched the morning after their newest bar: every bar is a finished close (decision D15).
const FETCHED_JAN6 = '2026-01-06T14:00:00Z';
test('aligned returns use only dates where every symbol has a close', () => {
  const m = closeMaps({
    A: { retrieved_at_utc: FETCHED_JAN6, closes: [{ date: '2026-01-01', close: 10 }, { date: '2026-01-02', close: 11 }, { date: '2026-01-05', close: 12.1 }] },
    B: { retrieved_at_utc: FETCHED_JAN6, closes: [{ date: '2026-01-01', close: 20 }, { date: '2026-01-05', close: 22 }] },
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
  const maps = closeMaps({ A: { retrieved_at_utc: FETCHED_JAN6, closes: [{ date: '2026-01-02', close: 10 }, { date: '2026-01-05', close: 11 }] },
    B: { retrieved_at_utc: FETCHED_JAN6, closes: [{ date: '2026-01-02', close: 5 }, { date: '2026-01-05', close: 5.5 }] } });
  const r = alignedReturns(maps, ['A', 'B'], '2026-06-01');
  assert.deepEqual(r.dates, []);
  assert.deepEqual(r.rets, { A: [], B: [] });
  assert.equal(alignedReturns(maps, ['A', 'B'], '2026-01-01').dates.length, 1);
});

// ---------- best and worst days ----------
// A hand-made series: statement (9:45), Sept 22 close, then four full days; a trade on day 4 moves $100 in.
const daysPayload = () => ({ daily: {
  dates: ['2026-09-22', '2026-09-22', '2026-09-23', '2026-09-24', '2026-09-25', '2026-09-28'],
  ts: ['2026-09-22T13:45:00Z', '2026-09-22T20:00:00Z', '2026-09-23T20:00:00Z', '2026-09-24T20:00:00Z', '2026-09-25T20:00:00Z', '2026-09-28T20:00:00Z'],
  twr: [0, 0.05, 0.05, 0.05, 0.05, 0.05], ret: [0, 0.05, 0.02, -0.01, 0.03, -0.02],
  value: ['1000', '1050', '1071', '1060.29', '1195.10', '1171.20'], flow: ['0', '0', '0', '0', '100', '0'],
  spy: [null, 500, 505, 500, 510, 505], contrib: {}, weight: {},
} });

test('day rows: Sept 22 (statement to close) is left out; dollars take out the money a trade moved; gap is club minus SPY', () => {
  const rows = dayRows(dailyFrom(daysPayload()));
  assert.deepEqual(rows.map(r => r.date), ['2026-09-23', '2026-09-24', '2026-09-25', '2026-09-28']);
  near(rows[0].usd, 21, 1e-6);                 // 1071 - 1050
  near(rows[2].usd, 1195.10 - 1060.29 - 100, 1e-6);   // the $100 bought with new money is not a gain
  assert.equal(rows[2].trade, true); assert.equal(rows[0].trade, false);
  near(rows[0].spy, 0.01); near(rows[0].gap, 0.01);  // 2% club vs 1% SPY
});

test('rank days: best and worst by each measure, earlier day first on a tie, no padding', () => {
  const R = rankDays(dayRows(dailyFrom(daysPayload())), 'ret', 10);
  assert.deepEqual(R.best.map(r => [r.date, r.rank]), [['2026-09-25', 1], ['2026-09-23', 2], ['2026-09-24', 3], ['2026-09-28', 4]]);
  assert.equal(R.worst[0].date, '2026-09-28'); assert.equal(R.count, 4); assert.equal(R.live, null);
  const tie = rankDays([{ t: 2, x: 1 }, { t: 1, x: 1 }, { t: 3, x: NaN }], 'x', 10);
  assert.deepEqual(tie.best.map(r => r.t), [1, 2]); assert.equal(tie.count, 2);
  assert.equal(rankDays(dayRows(dailyFrom(daysPayload())), 'usd', 2).best.length, 2);
});

test('rank days: today is ranked with the rest; a live point for a saved day, or after a missed close, is never counted', () => {
  const live = { t: Date.parse('2026-09-29T17:00:00Z'), ymd: '2026-09-29', twr: (1.05 * 1.04) - 1, usd: 46.8, spy: 510.05, spyPrev: 505 };
  const R = rankDays(dayRows(dailyFrom(daysPayload(), live)), 'ret', 10);
  assert.equal(R.live.date, '2026-09-29'); assert.equal(R.live.rank, 1); near(R.live.ret, 0.04, 1e-9); near(R.live.usd, 46.8);
  near(R.live.spy, 0.01, 1e-9);
  // same date as the newest saved close: the same day again
  const again = dayRows(dailyFrom(daysPayload(), { ...live, ymd: '2026-09-28' }));
  assert.equal(again.some(r => r.live), false);
  // quotes' previous close is not the newest saved close (a missed build): the live figures span two days
  const lag = dayRows(dailyFrom(daysPayload(), { ...live, spyPrev: 498 }));
  assert.equal(lag.some(r => r.live), false);
});

test('rank days: a missed close is caught by the calendar even when SPY barely moved', () => {
  // newest saved close is Sept 28 (a Monday); the live day is Sept 30, so Sept 29 is missing. SPY's
  // previous close matches the saved one, so only the date shows the gap.
  const live = { t: Date.parse('2026-09-30T17:00:00Z'), ymd: '2026-09-30', twr: 0.06, usd: 10, spy: 506, spyPrev: 505,
    prevYmd: prevTradingDay('2026-09-30') };
  assert.equal(dayRows(dailyFrom(daysPayload(), live)).some(r => r.live), false);
  const ok = { ...live, ymd: '2026-09-29', t: Date.parse('2026-09-29T17:00:00Z'), prevYmd: prevTradingDay('2026-09-29') };
  assert.equal(dayRows(dailyFrom(daysPayload(), ok)).some(r => r.live), true);
});

test('previous trading day skips weekends and exchange holidays', () => {
  assert.equal(prevTradingDay('2026-09-28'), '2026-09-25');                    // Monday -> Friday
  assert.equal(prevTradingDay('2026-11-27', ['2026-11-26']), '2026-11-25');    // day after Thanksgiving
  assert.equal(prevTradingDay('2026-12-17'), '2026-12-16');
});

test('a live point for a day already saved is not added (it counted every holding\'s day twice)', () => {
  const P = { daily: { dates: ['2026-12-16', '2026-12-16', '2026-12-17'], ts: ['2026-12-16T14:45:00Z', '2026-12-16T21:00:00Z', '2026-12-17T21:00:00Z'],
    twr: [0, 0.01, 0.02], ret: [0, 0.01, 0.0099], contrib: { A: [0, 0.01, 0.0099] }, weight: { A: [1, 1, 1] } } };
  const sameDay = { t: Date.parse('2026-12-17T21:02:48Z'), ymd: '2026-12-17', twr: 0.02, moves: { A: 0.0099 } };
  const D = dailyFrom(P, sameDay);
  assert.equal(D.t.length, 3); assert.equal(D.live, undefined);
  near(D.contrib.A.reduce((a, b) => a + b, 0), 0.0199, 1e-12);        // not 0.0298
  const nextDay = { ...sameDay, t: Date.parse('2026-12-18T15:00:00Z'), ymd: '2026-12-18', twr: 0.03 };
  assert.equal(dailyFrom(P, nextDay).t.length, 4);
});

// ---------- one day (day.html) ----------
// A small daily series: the statement, the Sept 22 close, then two days. A holds 60% and B 40% at the start;
// on Sept 24 the club buys C with 10 of new money, and B goes ex-dividend.
const oneDay = () => ({
  dates: ['2026-09-22', '2026-09-22', '2026-09-23', '2026-09-24'],
  ret: [0, 0.01, -0.02, 0.005],
  value: [100, 101, 98.98, 108.98 * 1.005],   // Sept 24: (98.98 + 10 moved in) x 1.005
  contrib: { A: [0, 0.012, -0.006, 0.004], B: [0, -0.002, -0.014, -0.001], C: [0, 0, 0, 0.002] },
  divContrib: { B: [0, 0, 0, 0.0005] },
  weight: { A: [0.6, 0.6059, 0.6, 0.55], B: [0.4, 0.3941, 0.4, 0.36], C: [0, 0, 0, 0.09] },
});

test('dayIndices and dayIndex: Sept 22 is day 1 (statement to close); a date with no day shows the day before', () => {
  const { dates } = oneDay(), days = dayIndices(dates);
  assert.deepEqual(days, [1, 2, 3]);
  assert.deepEqual(dayIndices(['2026-09-22', '2026-09-22', '2026-09-23', '2026-09-23']), [1, 3], 'one index per date: its last point');
  assert.deepEqual(dayIndices(['2026-09-22']), []);
  assert.equal(dayIndex(days, dates, '2026-09-22'), 1);
  assert.equal(dayIndex(days, dates, '2026-09-23'), 2);
  assert.equal(dayIndex(days, dates, '2026-09-26'), 3, 'a Saturday: the Friday before');
  assert.equal(dayIndex(days, dates, '2026-01-01'), 1, 'before the first day: the first day');
  assert.equal(dayIndex([], dates, '2026-09-23'), -1);
});

test('dayBreakdown: the bars add up to the day exactly, dollars on the money at work that morning', () => {
  const D = oneDay();
  const b = dayBreakdown(D, 3, { move: s => (s === 'A' ? 0.008 : null), traded: new Set(['C']) });
  near(b.rows.reduce((a, r) => a + r.contrib, 0), D.ret[3]);
  near(b.rows.reduce((a, r) => a + r.total, 0), b.total);
  near(b.ret, 0.005); near(b.total, 0.0055); near(b.div, 0.0005);
  near(b.base, 108.98);                                   // previous value + the 10 a trade moved in
  near(b.dollars, 0.0055 * 108.98);
  near(b.rows.reduce((a, r) => a + r.dollars, 0), b.dollars);
  near(b.value, 108.98 * 1.005);
  assert.deepEqual(b.rows.map(r => r.symbol), ['A', 'C', 'B']);
  // A and B: held at the start, no trade: own move from the series' own closes, not opts.move, so the
  // sign agrees with the contribution. The 10 moved in sits in the denominator: x 108.98 / 98.98.
  near(b.rows[0].move, 0.004 * 108.98 / (0.6 * 98.98));
  near(b.rows[2].move, -0.001 * 108.98 / (0.4 * 98.98));
  assert.equal(b.rows[1].move, null, 'C was bought that day: no move without a close');
  near(b.rows[1].w1, 0.09);
  // Sept 22 runs from the statement: contribution / weight at the start (101 / 1.01 = 100, no money moved)
  near(dayBreakdown(D, 1).rows.find(r => r.symbol === 'A').move, 0.012 / 0.6);
  assert.equal(dayBreakdown(D, 0), null);
  assert.equal(dayBreakdown(D, 9), null);
  const pct = dayBreakdown({ ...D, value: null }, 2);
  assert.equal(pct.dollars, null); assert.equal(pct.rows[0].dollars, null);
  near(pct.rows.find(r => r.symbol === 'A').move, -0.006 / 0.6059, 1e-12);   // no values: contribution / weight at the start
});

test('dayBreakdown: a holding traded that day takes its move from its closes, even with a starting weight; the last day is the upper bound', () => {
  const D = oneDay();
  // A is held at 60% and also traded on Sept 24: contribution / weight would mix in the trade, so opts.move
  const b = dayBreakdown(D, 3, { move: s => (s === 'A' ? 0.008 : null), traded: new Set(['A']) });
  const A = b.rows.find(r => r.symbol === 'A');
  assert.ok(A.w0 > 0);
  near(A.move, 0.008, 1e-12);
  assert.equal(dayBreakdown(D, 3, { traded: new Set(['A']) }).rows.find(r => r.symbol === 'A').move, null, 'traded, no close: no move');
  // index boundary: the last point is a day, one past it is not, nor a fraction
  assert.equal(dayBreakdown(D, D.ret.length - 1).i, 3);
  assert.equal(dayBreakdown(D, D.ret.length), null);
  assert.equal(dayBreakdown(D, 2.5), null);
  // the live point's contributions are scaled to its return, so its move comes from the quotes (opts.move)
  const L = dayBreakdown({ ...D, live: true }, 3, { move: () => 0.01 });
  near(L.rows.find(r => r.symbol === 'B').move, 0.01, 1e-12);
});

test('liveDayOk and withoutLive: the day page keeps today by the rule Performance uses', () => {
  const live = { t: Date.parse('2026-09-29T17:00:00Z'), ymd: '2026-09-29', twr: (1.05 * 1.04) - 1, usd: 46.8, spy: 510.05, spyPrev: 505,
    prevYmd: prevTradingDay('2026-09-29') };
  const ok = dailyFrom(daysPayload(), live);
  assert.equal(liveDayOk(ok), true);
  assert.equal(liveDayOk(dailyFrom(daysPayload())), false, 'no live point');
  assert.equal(liveDayOk(dailyFrom(daysPayload(), { ...live, ymd: '2026-09-28' })), false, 'same date as the newest close');
  assert.equal(liveDayOk(dailyFrom(daysPayload(), { ...live, spyPrev: 498 })), false, 'SPY previous close is not the saved one');
  assert.equal(liveDayOk(dailyFrom(daysPayload(), { ...live, ymd: '2026-09-30', t: Date.parse('2026-09-30T17:00:00Z'), prevYmd: prevTradingDay('2026-09-30') })), false, 'a missed close');
  // dayRows and liveDayOk agree
  assert.equal(dayRows(ok).some(r => r.live), liveDayOk(ok));
  const W = withoutLive(ok), base = dailyFrom(daysPayload());
  assert.equal(W.live, false); assert.equal(ok.live, true, 'the original is unchanged');
  for (const k of ['t', 'dates', 'twr', 'twrTotal', 'ret', 'value', 'flow', 'spy', 'level', 'levelTotal']) assert.deepEqual(W[k], base[k], k);
  assert.deepEqual(dayRows(W).map(r => r.date), dayRows(base).map(r => r.date));
  assert.equal(withoutLive(base), base);
});

test('liveDayOk: Dec 1 after a pre-auction 4:00 PM save keeps today once daily.spy is the official close (D15)', () => {
  // Nov 30: the 4:00 PM save had SPY $731.66; Yahoo's official close (after the closing auction) was
  // $732.92, and Dec 1's quotes give that as SPY's previous close. 0.172% apart: over the 0.05% check.
  const payload = spy30 => ({ daily: {
    dates: ['2026-09-22', '2026-11-27', '2026-11-30'],
    ts: ['2026-09-22T13:45:00Z', '2026-11-27T18:00:00Z', '2026-11-30T21:00:00Z'],
    twr: [0, -0.02, -0.01], ret: [0, -0.02, 0.0102], value: ['1000', '980', '990'], flow: ['0', '0', '0'],
    spy: [null, 728.32, spy30], contrib: {}, weight: {},
  } });
  const live = { t: Date.parse('2026-12-01T17:00:00Z'), ymd: '2026-12-01', twr: 0.0085, usd: 18.4, spy: 739.05, spyPrev: 732.92,
    prevYmd: prevTradingDay('2026-12-01') };
  const official = dailyFrom(payload(732.92), live), saved = dailyFrom(payload(731.66), live);
  assert.equal(liveDayOk(official), true, 'official close: today is a day of its own');
  assert.equal(liveDayOk(saved), false, 'the old 4:00 PM save: today was dropped all day');
  const row = dayRows(official).find(r => r.live);
  near(row.spy, 739.05 / 732.92 - 1, 1e-12);       // +0.84%, the S&P 500's published day
});

test("liveDayOk: on SPY's ex-dividend day Yahoo's previous close is the close less the dividend", () => {
  // Dec 18, 2026, the third Friday of December: SPY's quote said previous close $716.80; the official Dec 17
  // close was $719.14 ($2.34 apart, the dividend). Any other day the 0.05% check stands.
  assert.equal(spyExDividendDay('2026-12-18'), true);
  assert.equal(spyExDividendDay('2026-12-17'), false);
  assert.equal(spyExDividendDay('2026-11-20'), false, 'not a quarter-end month');
  assert.equal(spyExDividendDay('2025-12-19'), true);
  assert.equal(spyExDividendDay('2025-09-19'), true);
  assert.equal(spyExDividendDay('2027-03-18', ['2027-03-19']), true, 'the Friday a holiday: the Thursday');
  const payload = { calendar: { weekday_holidays: [] }, daily: {
    dates: ['2026-09-22', '2026-12-16', '2026-12-17'],
    ts: ['2026-09-22T13:45:00Z', '2026-12-16T21:00:00Z', '2026-12-17T21:00:00Z'],
    twr: [0, -0.07, -0.05], ret: [0, -0.07, 0.0215], value: ['1000', '930', '950'], flow: ['0', '0', '0'],
    spy: [null, 696.15, 719.14], contrib: {}, weight: {},
  } };
  const live = { t: Date.parse('2026-12-18T15:00:00Z'), ymd: '2026-12-18', twr: -0.049, usd: 1, spy: 718.44, spyPrev: 716.80,
    prevYmd: prevTradingDay('2026-12-18') };
  assert.equal(liveDayOk(dailyFrom(payload, live)), true, 'ex-dividend day: the lower previous close is SPY going ex');
  assert.equal(liveDayOk(dailyFrom(payload, { ...live, spyPrev: 721.5 })), false, 'above the saved close is not a dividend');
  assert.equal(spyPrevMatches(716.80, 719.14, false), false, 'any other day: still 0.05%');
  assert.equal(spyPrevMatches(716.80, 719.14, true), true);
  assert.equal(spyPrevMatches(700, 719.14, true), false, 'over 1% below is not a dividend');
});

// ---------- finished closes only (decision D15; the same rule as tools/risk.py load_closes) ----------
import { settledCloses, fetchedAt, zonedMs, benchLevelsFrom, SETTLE_MINUTES } from '../web/analytics.js';

const CAL = { weekday_holidays: ['2026-12-25'], early_closes: { '2026-11-27': '13:00' } };
const ONE_DOLLAR = [{ date: '2026-12-15', close: 700 }, { date: '2026-12-16', close: 710 }, { date: '2026-12-17', close: 1 }];
const lastDate = f => settledCloses(f, CAL).at(-1)[0];

test('settledCloses: a bar fetched before close + 15 minutes is provisional, after it a close', () => {
  const at = t => ({ closes: ONE_DOLLAR, as_of_utc: '2026-12-17T21:00:00Z', retrieved_at_utc: t });
  assert.equal(lastDate(at('2026-12-17T21:05:00Z')), '2026-12-16');        // 4:05 PM ET
  assert.equal(lastDate(at('2026-12-17T21:14:59Z')), '2026-12-16');
  assert.equal(lastDate(at('2026-12-17T21:15:00Z')), '2026-12-17');        // 4:15 PM ET
  assert.equal(lastDate(at('2026-12-18T05:00:00Z')), '2026-12-17');
  // the fetch time decides, not the last-trade time; without a fetch time, as_of_utc is the bound
  assert.equal(lastDate({ closes: ONE_DOLLAR, as_of_utc: '2026-12-17T21:20:00Z', retrieved_at_utc: '2026-12-17T21:05:00Z' }), '2026-12-16');
  assert.equal(lastDate({ closes: ONE_DOLLAR, as_of_utc: '2026-12-17T21:15:00Z' }), '2026-12-17');
  // the browser and tools/risk.py SETTLE wait the same time
  assert.match(readFileSync(new URL('../tools/risk.py', import.meta.url), 'utf8'), new RegExp(`SETTLE = datetime\\.timedelta\\(minutes=${SETTLE_MINUTES}\\)`));
  // an early close settles 15 minutes after 1 PM ET (18:00Z in winter)
  const early = t => ({ closes: [{ date: '2026-11-25', close: 10 }, { date: '2026-11-27', close: 11 }], retrieved_at_utc: t });
  assert.equal(lastDate(early('2026-11-27T18:14:00Z')), '2026-11-25');
  assert.equal(lastDate(early('2026-11-27T18:15:00Z')), '2026-11-27');
});

test('settledCloses: no usable fetch time never accepts the newest bar, whatever the clock; a naive time is unusable', () => {
  assert.equal(lastDate({ closes: ONE_DOLLAR }), '2026-12-16');                        // the planted $1 bar
  // Council round 2 (R1): the old rule kept a timestamp-free newest bar once the clock passed its day. A $1 bar
  // dated a session long finished (any run after Nov 2026: the "next day" case) is still not a close.
  const nov = [{ date: '2026-11-18', close: 590 }, { date: '2026-11-19', close: 595 }, { date: '2026-11-20', close: 1 }];
  assert.deepEqual(settledCloses({ closes: nov }, CAL), [['2026-11-18', 590], ['2026-11-19', 595]]);
  assert.equal(settledCloses.length, 1);                                               // no clock argument
  assert.deepEqual(settledCloses({ closes: ONE_DOLLAR.slice(0, 2) }, CAL), [['2026-12-15', 700]]);  // older bars stay
  assert.equal(fetchedAt({ retrieved_at_utc: '2026-12-17T21:20:00' }), null);
  assert.equal(fetchedAt({ retrieved_at_utc: '2026-12-17T21:20:00', as_of_utc: '2026-12-17T21:00:00Z' }), Date.parse('2026-12-17T21:00:00Z'));
  assert.equal(lastDate({ closes: ONE_DOLLAR, retrieved_at_utc: '2026-12-17T21:20:00' }), '2026-12-16');
  // closeMaps applies the same rule
  const m = closeMaps({ X: { closes: ONE_DOLLAR, retrieved_at_utc: '2026-12-17T21:05:00Z' }, Y: { closes: nov } }, CAL);
  assert.deepEqual([...m.get('X').keys()], ['2026-12-15', '2026-12-16']);
  assert.deepEqual([...m.get('Y').keys()], ['2026-11-18', '2026-11-19']);
});

test('settledCloses: every row dated an unverified or provisional newest date is dropped (council round 3, S1)', () => {
  // Astra: two Dec 17 rows ($719 and $1) and no fetch time. Sorting put $1 first and one pop kept it.
  const two = [{ date: '2026-12-16', close: 710 }, { date: '2026-12-17', close: 719 }, { date: '2026-12-17', close: 1 }];
  assert.deepEqual(settledCloses({ closes: two }, CAL), [['2026-12-16', 710]]);
  assert.deepEqual(settledCloses({ closes: two, retrieved_at_utc: '2026-12-17T21:05:00Z' }, CAL), [['2026-12-16', 710]]);   // 4:05 PM ET
  assert.deepEqual(settledCloses({ closes: two, retrieved_at_utc: 'not a time' }, CAL), [['2026-12-16', 710]]);
});

test('zonedMs reads fetch times exactly as tools/risk.py does (shared fixture; lowercase z is a zone)', () => {
  // Council round 2 (R2): the browser rejected "...z" and the build rejected nothing the browser read the same way.
  // Council round 3 (S2): the browser took "T24:00Z" and rolled Feb 30 into March; the build took a zone minute of 60.
  const { cases } = JSON.parse(readFileSync(new URL('./fixtures/zoned-times.json', import.meta.url), 'utf8'));
  assert.ok(cases.length >= 10);
  for (const c of cases) assert.equal(zonedMs(c.s), c.utc === null ? null : Date.parse(c.utc), c.s);
  assert.equal(fetchedAt({ retrieved_at_utc: '2026-12-17T21:20:00z' }), Date.parse('2026-12-17T21:20:00Z'));
});

test('zonedMs rejects year 0000 as tools/risk.py does (shared fixture zoned-times-years.json)', () => {
  // Council round 4 (Astra): Date.parse reads "0000-01-01T00:00:00Z"; Python's datetime has no year 0.
  const { cases } = JSON.parse(readFileSync(new URL('./fixtures/zoned-times-years.json', import.meta.url), 'utf8'));
  assert.ok(cases.some(c => c.s.startsWith('0000') && c.utc === null));
  for (const c of cases) assert.equal(zonedMs(c.s), c.utc === null ? null : Date.parse(c.utc), c.s);
  assert.equal(fetchedAt({ retrieved_at_utc: '0000-01-01T00:00:00Z', as_of_utc: '2026-12-17T21:00:00Z' }), Date.parse('2026-12-17T21:00:00Z'));
});

test('benchLevelsFrom: a 4:05 PM provisional bar never sets a finished day (Astra: report showed December -99.86%)', () => {
  // A daily series that ends on a finished Dec 17 (a saved closing snapshot stands in: SPY $705).
  const daily = { dates: ['2026-12-15', '2026-12-16', '2026-12-17'], spy: [null, 710, 705], live: false };
  const P = { history: [{ spy: '700' }], calendar: CAL, dividends: [], quotes: { items: [] } };
  const fetched = { as_of_utc: '2026-12-17T21:00:00Z', retrieved_at_utc: '2026-12-17T21:05:00Z' };
  const files = { SPY: { ...fetched, closes: ONE_DOLLAR }, QQQ: { ...fetched, closes: [
    { date: '2026-12-15', close: 600 }, { date: '2026-12-16', close: 612 }, { date: '2026-12-17', close: 1 }] } };
  const lv = benchLevelsFrom(P, daily, files, ['SPY', 'QQQ'], false);
  near(lv.SPY.at(-1), 705 / 700);           // the daily series' own SPY price, the club's basis
  near(lv.SPY[1], 710 / 700);
  near(lv.QQQ.at(-1), 612 / 612);           // Dec 17 not settled: the newest finished close (Dec 16)
  // once the file is fetched after 4:15 PM, QQQ's Dec 17 close counts; SPY still follows daily.spy
  const later = { as_of_utc: '2026-12-17T21:00:00Z', retrieved_at_utc: '2026-12-17T21:20:00Z' };
  const lv2 = benchLevelsFrom(P, daily, { SPY: { ...later, closes: ONE_DOLLAR }, QQQ: { ...later, closes: files.QQQ.closes } }, ['SPY', 'QQQ'], false);
  near(lv2.SPY.at(-1), 705 / 700);
  near(lv2.QQQ.at(-1), 1 / 612);
});

test('benchLevelsFrom: the live point uses the SPY quote and today\'s saved bar for the others', () => {
  const daily = { dates: ['2026-12-15', '2026-12-16', '2026-12-17'], spy: [null, 710, 720], live: true };
  const P = { history: [{ spy: '700' }], calendar: CAL, dividends: [], quotes: { items: [{ symbol: 'SPY', price: '720' }] } };
  const fetched = { as_of_utc: '2026-12-17T18:00:00Z', retrieved_at_utc: '2026-12-17T18:01:00Z' };   // 1 PM ET, trading
  const files = { QQQ: { ...fetched, closes: [{ date: '2026-12-15', close: 600 }, { date: '2026-12-16', close: 612 }, { date: '2026-12-17', close: 618 }] } };
  const lv = benchLevelsFrom(P, daily, { ...files, SPY: { ...fetched, closes: ONE_DOLLAR } }, ['SPY', 'QQQ'], false);
  near(lv.SPY.at(-1), 720 / 700);
  near(lv.QQQ.at(-1), 618 / 612);
});
