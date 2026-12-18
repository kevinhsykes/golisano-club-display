// Portfolio analytics for the web pages: ranges, drawdown, volatility, correlation, attribution,
// what-if and the projection cone. Pure functions over plain arrays, no DOM, so test/analytics.test.mjs
// checks each one against numbers worked out by hand. Every method here is also stated in words on
// methods.html; keep the two in step.

import { etParts } from './core.js';

export const DAY = 86400000;
export const TRADING_DAYS = 252;

// ---------- the daily series from build.py (payload.daily) ----------
// Returns { t, dates, twr, twrTotal, level, levelTotal, ret, value?, index? } with one entry per point.
// level = 1 + twr (growth of 1 since the statement). Live point appended when quotes are newer than the
// last close: its return comes from the caller (sinceStatement), so the page and the headline agree.
export function dailyFrom(payload, live = null) {
  const d = payload.daily;
  if (!d || !Array.isArray(d.dates) || d.dates.length < 2) return null;
  const out = {
    t: d.ts.map(x => Date.parse(x)), dates: [...d.dates], twr: [...d.twr], twrTotal: [...(d.twr_total || d.twr)],
    ret: [...d.ret], value: d.value ? d.value.map(Number) : null, index: d.index ? [...d.index] : null,
    contrib: Object.fromEntries(Object.entries(d.contrib || {}).map(([s, v]) => [s, [...v]])),
    divContrib: Object.fromEntries(Object.entries(d.div_contrib || {}).map(([s, v]) => [s, [...v]])),
    weight: d.weight || {},
    flow: d.flow ? d.flow.map(Number) : null, spy: d.spy ? d.spy.map(x => (x === null ? null : Number(x))) : null,
  };
  // A live point only for a day after the newest saved one: quotes a few minutes after a saved close
  // belong to that saved day, and a second point for it counted every holding's whole day twice
  // (overview contribution total -5.57 against the -9.4% return, Dec 17 after the close).
  if (live && live.t > out.t.at(-1) + 60000 && Number.isFinite(live.twr) && !(live.ymd && live.ymd <= out.dates.at(-1))) {
    const prev = out.twr.at(-1);
    out.t.push(live.t); out.dates.push(live.ymd || out.dates.at(-1));
    out.ret.push((1 + live.twr) / (1 + prev) - 1);
    out.twr.push(live.twr);
    out.twrTotal.push(Number.isFinite(live.twrTotal) ? live.twrTotal : (1 + out.twrTotal.at(-1)) * (1 + live.twr) / (1 + prev) - 1);
    if (out.value) out.value.push(live.value ?? null);
    if (out.index) out.index.push(live.index ?? null);
    if (out.flow) out.flow.push(null);   // the live day's dollars come from the caller (live.usd)
    if (out.spy) out.spy.push(Number.isFinite(live.spy) ? live.spy : null);
    out.liveUsd = Number.isFinite(live.usd) ? live.usd : null;
    out.liveSpyPrev = Number.isFinite(live.spyPrev) ? live.spyPrev : null;
    out.livePrevYmd = live.prevYmd || null;
    out.liveSpyEx = spyExDividendDay(live.ymd || out.dates.at(-1), payload.calendar?.weekday_holidays || []);
    // Each holding's share of the live point, so contribution columns add up to the live return:
    // weight at the last close x the stock's move since then, scaled to the live point's return
    // (cash and rounding make the raw sum differ slightly). Unscaled when that return is ~0.
    const r = out.ret.at(-1), raw = {};
    for (const s of Object.keys(out.contrib)) {
      const w = Number((out.weight[s] || []).at(-1)) || 0, m = Number(live.moves?.[s]);
      raw[s] = Number.isFinite(m) ? w * m : 0;
    }
    const sum = Object.values(raw).reduce((x, y) => x + y, 0);
    const k = Math.abs(sum) > 1e-9 && Math.abs(r) > 1e-9 ? r / sum : 1;
    for (const s of Object.keys(out.contrib)) out.contrib[s].push(raw[s] * k);
    for (const s of Object.keys(out.divContrib)) out.divContrib[s].push(0);
    out.live = true;
  }
  out.level = out.twr.map(x => 1 + x);
  out.levelTotal = out.twrTotal.map(x => 1 + x);
  return out;
}

// ---------- best and worst days ----------
// SPY goes ex-dividend on the third Friday of March, June, September and December (the trading day before
// it when that Friday is an exchange holiday). On that day Yahoo's quote gives as "previous close" the
// close less the dividend (Dec 18, 2026: $716.80 against the $719.14 official close of Dec 17).
export function spyExDividendDay(ymd, holidays = []) {
  const [y, m] = ymd.split('-').map(Number);
  if (m % 3) return false;
  const first = new Date(Date.UTC(y, m - 1, 1)).getUTCDay();
  let ex = `${y}-${String(m).padStart(2, '0')}-${String(1 + ((5 - first + 7) % 7) + 14).padStart(2, '0')}`;
  if (holidays.includes(ex)) ex = prevTradingDay(ex, holidays);
  return ymd === ex;
}
// Whether SPY's quoted previous close is the saved close before it: within 0.05%, or on SPY's ex-dividend
// day up to 1% below it (the dividend is about 0.3%). A missed session is caught by the calendar as well.
export function spyPrevMatches(prev, saved, exDay = false) {
  const r = prev / saved - 1;
  return Math.abs(r) <= 0.0005 || (exDay && r < 0 && r >= -0.01);
}
// The trading day before `ymd` (YYYY-MM-DD): weekends and the exchange's weekday holidays skipped.
export function prevTradingDay(ymd, holidays = []) {
  const off = new Set(holidays), d = new Date(`${ymd}T12:00:00Z`);
  for (let k = 0; k < 14; k++) {
    d.setUTCDate(d.getUTCDate() - 1);
    const y = d.toISOString().slice(0, 10), w = d.getUTCDay();
    if (w !== 0 && w !== 6 && !off.has(y)) return y;
  }
  return null;
}
// One row per full trading day: the club's return, its dollar change with money moved by trades taken out
// (value - previous value - flow), the S&P 500 (SPY price) that day and the gap in points. Point 0 (the
// 9:45 AM statement) and point 1 (Sept 22, statement to close: not a full day) are left out. A live
// point whose date is already saved is the same day again, so it is dropped, never counted twice.
// Whether the live point (dailyFrom's last point when D.live) is a day of its own. A live point whose date
// is already saved is the same day again (after-hours drift). The live day must also start from the newest
// saved close: when saved closes lag (a missed build), the quotes' previous close is not that point and the
// live figures would span two days. That is caught by SPY's previous close and, since SPY can close at
// nearly the same price two days running, by the exchange calendar too (the trading day before the live
// one must be the newest saved). false when there is no live point.
export function liveDayOk(D) {
  if (!D?.live) return false;
  const i = D.dates.length - 1;
  if (i < 1 || D.dates[i] === D.dates[i - 1]) return false;
  if (D.liveSpyPrev && D.spy?.[i - 1] && !spyPrevMatches(D.liveSpyPrev, D.spy[i - 1], D.liveSpyEx)) return false;
  if (D.livePrevYmd && D.dates[i - 1] !== D.livePrevYmd) return false;
  return true;
}
// The series without its live point (a copy; D unchanged). D itself when it has no live point.
export function withoutLive(D) {
  if (!D?.live) return D;
  const cut = a => (Array.isArray(a) ? a.slice(0, -1) : a);
  const o = { ...D, live: false, liveUsd: null, liveSpyPrev: null, livePrevYmd: null };
  for (const k of ['t', 'dates', 'twr', 'twrTotal', 'ret', 'value', 'index', 'level', 'levelTotal', 'flow', 'spy']) o[k] = cut(D[k]);
  o.contrib = Object.fromEntries(Object.entries(D.contrib || {}).map(([s, v]) => [s, cut(v)]));
  o.divContrib = Object.fromEntries(Object.entries(D.divContrib || {}).map(([s, v]) => [s, cut(v)]));
  return o;
}
export function dayRows(D) {
  if (!D) return [];
  const n = D.dates.length, rows = [];
  for (let i = 2; i < n; i++) {
    const live = !!D.live && i === n - 1;
    if (live && !liveDayOk(D)) continue;
    const ret = D.ret[i];
    const usd = !D.value ? null : live ? D.liveUsd ?? null
      : Number.isFinite(D.value[i]) && Number.isFinite(D.value[i - 1]) ? D.value[i] - D.value[i - 1] - (D.flow?.[i] || 0) : null;
    const s0 = D.spy?.[i - 1], s1 = D.spy?.[i];
    const spy = s0 > 0 && s1 > 0 ? s1 / s0 - 1 : null;
    rows.push({ i, date: D.dates[i], t: D.t[i], live, ret, usd, spy, gap: spy === null ? null : ret - spy, trade: !!D.flow?.[i] });
  }
  return rows;
}
// The n best and n worst rows by key ('ret', 'usd' or 'gap'), each with its rank (1 = best, or 1 = worst).
// Rows without the figure are left out. Ties: the earlier day ranks first. A list is not padded and its
// rows keep their sign: with few up days, a "best" day can be a loss. live: the live row and its rank
// from the top, so a page can show it even when it is in neither list.
export function rankDays(rows, key, n = 10) {
  const ok = rows.filter(r => Number.isFinite(r[key]));
  const desc = [...ok].sort((a, b) => b[key] - a[key] || a.t - b.t);
  const asc = [...ok].sort((a, b) => a[key] - b[key] || a.t - b.t);
  const lv = ok.find(r => r.live);
  return {
    count: ok.length,
    best: desc.slice(0, n).map((r, k) => ({ ...r, rank: k + 1 })),
    worst: asc.slice(0, n).map((r, k) => ({ ...r, rank: k + 1 })),
    live: lv ? { ...lv, rank: desc.indexOf(lv) + 1 } : null,
  };
}

// The base point of a range: the last point at or before `fromMs` (0 when none or fromMs is null), so the
// first day inside the range has its move counted. Always leaves at least 2 points.
export function startIndex(ts, fromMs) {
  if (fromMs === null || fromMs === undefined) return 0;
  let i = 0;
  for (let k = 0; k < ts.length; k++) if (ts[k] <= fromMs) i = k;
  return Math.max(0, Math.min(i, ts.length - 2));
}

// Range presets. 'since' = everything since the statement.
export function rangeStart(key, lastMs, firstMs) {
  const back = { '1w': 7, '1m': 30, '3m': 91, '6m': 182, '1y': 365 }[key];
  if (!back) return firstMs;
  return Math.max(firstMs, lastMs - back * DAY);
}

// Growth levels rebased to 0% at index i0: (L_i / L_i0) - 1.
export const rebase = (levels, i0 = 0) => levels.map(l => l / levels[i0] - 1);

// Simple returns from a level series.
export const returnsOf = levels => levels.slice(1).map((l, i) => l / levels[i] - 1);

// ---------- statistics ----------
export const mean = xs => xs.reduce((a, b) => a + b, 0) / xs.length;
// Sample standard deviation (n - 1). NaN below 2 values.
export function stdev(xs) {
  if (xs.length < 2) return NaN;
  const m = mean(xs);
  return Math.sqrt(xs.reduce((a, x) => a + (x - m) ** 2, 0) / (xs.length - 1));
}
export const annualVol = (rets, per = TRADING_DAYS) => stdev(rets) * Math.sqrt(per);

// Rolling annualised volatility over `win` returns. Entry k covers returns k-win+1..k; null before that.
export function rollingVol(rets, win = 20, per = TRADING_DAYS) {
  return rets.map((_, k) => (k + 1 < win ? null : annualVol(rets.slice(k + 1 - win, k + 1), per)));
}

export function covariance(a, b) {
  const n = Math.min(a.length, b.length);
  if (n < 2) return NaN;
  const ma = mean(a.slice(0, n)), mb = mean(b.slice(0, n));
  let s = 0;
  for (let i = 0; i < n; i++) s += (a[i] - ma) * (b[i] - mb);
  return s / (n - 1);
}
export function correlation(a, b) {
  const c = covariance(a, b), sa = stdev(a), sb = stdev(b);
  return sa > 0 && sb > 0 ? c / (sa * sb) : NaN;
}
// beta of y on x (y = alpha + beta x): cov(x, y) / var(x)
export function betaOf(x, y) {
  const v = covariance(x, x);
  return v > 0 ? covariance(x, y) / v : NaN;
}

// ---------- drawdown ----------
// For a level series: drawdown at each point (L / running peak - 1), the deepest one, and whether the
// series has climbed back to that peak since.
export function drawdown(levels) {
  let peak = -Infinity, peakI = 0, worst = 0, worstI = 0, worstPeakI = 0;
  const dd = levels.map((l, i) => {
    if (l > peak) { peak = l; peakI = i; }
    const x = l / peak - 1;
    if (x < worst) { worst = x; worstI = i; worstPeakI = peakI; }
    return x;
  });
  const recoveredI = worst < 0 ? levels.findIndex((l, i) => i > worstI && l >= levels[worstPeakI]) : -1;
  return { dd, max: worst, troughI: worstI, peakI: worstPeakI, recoveredI, current: dd.at(-1) };
}

// ---------- closes from web/data/history ----------
// Finished closes only (decision D15), the same rule as tools/risk.py load_closes: Yahoo's bar for a session
// is the official close only once the closing auction has printed, so a bar counts only when the file was
// fetched (retrieved_at_utc, else as_of_utc, which is never later) at least SETTLE_MINUTES after that
// session's close (16:00 ET, or the early close in the payload's exchange calendar). A provisional newest
// bar is dropped. A file with no usable fetch time never has its newest bar accepted, whatever the clock says:
// nothing was re-fetched, so that bar may still be the intraday or pre-auction price it was when the file was
// written, and when several rows carry that newest date none of them is a close (which one is real can not be
// told). Older bars stay. A time without a zone names no moment.
export const SETTLE_MINUTES = 15;
const closeMinutes = (ymd, cal) => {
  const t = cal?.early_closes?.[ymd];
  return t ? Number(t.slice(0, 2)) * 60 + Number(t.slice(3, 5)) : 16 * 60;
};
// The one time format both readers accept (tools/risk.py ZONED; both tested on test/fixtures/zoned-times.json):
// a date, a time to the minute or second (optional fraction), and a zone (Z, z, +HH, +HHMM or +HH:MM). Every
// field is range-checked (Date.parse takes "T24:00" and rolls Feb 30 into March; Python rejects both): month
// 01-12, a day the month has, hour 00-23, minute and second 00-59, a zone of at most 23:59.
const ZONED = /^(\d{4})-(0[1-9]|1[0-2])-(0[1-9]|[12]\d|3[01])[T ](?:[01]\d|2[0-3]):[0-5]\d(?::[0-5]\d(?:\.\d{1,6})?)?(?:[Zz]|[+-](?:[01]\d|2[0-3])(?::?[0-5]\d)?)$/;
export function zonedMs(s) {
  const m = typeof s === 'string' ? ZONED.exec(s) : null;
  // Year 0000 is out of range for Python's datetime (tools/risk.py rejects it); Date.parse reads it.
  if (!m || m[1] === '0000' || Number(m[3]) > new Date(Date.UTC(Number(m[1]), Number(m[2]), 0)).getUTCDate()) return null;
  const iso = s.replace(' ', 'T').replace(/z$/, 'Z').replace(/([+-]\d\d)$/, '$1:00').replace(/([+-]\d\d)(\d\d)$/, '$1:$2');
  const t = Date.parse(iso);
  return Number.isFinite(t) ? t : null;
}
export function fetchedAt(file) {
  for (const k of ['retrieved_at_utc', 'as_of_utc']) {
    const t = zonedMs(file?.[k]);
    if (t !== null) return t;
  }
  return null;
}
export function settledAt(ymd, fetchedMs, cal) {
  const f = etParts(new Date(fetchedMs));
  return f.ymd > ymd || (f.ymd === ymd && f.minutes >= closeMinutes(ymd, cal) + SETTLE_MINUTES);
}
// [[date, close]] oldest first, finished closes only (see above).
export function settledCloses(file, cal = null) {
  const pts = (Array.isArray(file?.closes) ? file.closes : [])
    .filter(c => c && c.close !== null && c.close !== undefined && Number(c.close) > 0)
    .map(c => [c.date, Number(c.close)])
    .sort((a, b) => (a[0] < b[0] ? -1 : a[0] > b[0] ? 1 : 0));
  if (SETTLED.has(file)) return pts;   // settledFile already applied the rule (a second pass must not drop more)
  const f = fetchedAt(file);
  if (f !== null) {
    while (pts.length && !settledAt(pts.at(-1)[0], f, cal)) pts.pop();   // every row of a provisional date
  } else if (pts.length) {
    const newest = pts.at(-1)[0];
    while (pts.length && pts.at(-1)[0] === newest) pts.pop();             // every row dated the newest date
  }
  return pts;
}
// A history file with its closes cut to the finished ones (settledCloses), for code that reads file.closes
// directly (price charts, the holding page). The other fields (source, week52_*) are kept. Marked, so that
// settledCloses on the result returns it as it is: a file with no fetch time must lose its newest bar once only.
const SETTLED = new WeakSet();
export function settledFile(file, cal = null) {
  if (!file || SETTLED.has(file)) return file;
  const out = { ...file, closes: settledCloses(file, cal).map(([date, close]) => ({ date, close })) };
  SETTLED.add(out);
  return out;
}
// files: {sym: {closes: [{date, close}]}} -> Map(sym -> Map(date -> close)), finished closes only.
export function closeMaps(files, cal = null) {
  const m = new Map();
  for (const [s, f] of Object.entries(files)) {
    if (f && Array.isArray(f.closes)) m.set(s, new Map(settledCloses(f, cal)));
  }
  return m;
}

// Growth levels (1 = start) for each benchmark on the daily series' points. Point 0 is the statement
// (9:45 AM Sept 22): SPY uses the statement's SPY price; the others have no price for that minute, so they
// start at the Sept 22 close. SPY on every later point is the daily series' own SPY price (daily.spy: the
// official close on a finished session, D15, the price the club's SPY shares were valued at; the quote on
// the live point), so the benchmark and the club are measured at the same closes. QQQ, IWM and RSP use their
// finished closes (settledCloses): on a date whose close is not settled yet, the newest earlier close. On the
// live point they may use today's saved bar, which is the day in progress, like the live quotes.
// SPY with dividends adds each dividend per share (P.dividends) that went ex after `from`.
export function benchLevelsFrom(P, daily, files, ids, withDiv, from = daily.dates[0]) {
  const out = {};
  const dates = daily.dates, last = dates.length - 1, cal = P.calendar || null;
  for (const id of ids) {
    const f = files[id];
    const m = new Map(f ? settledCloses(f, cal) : []);
    if (!f && id !== 'SPY') continue;
    const liveBar = daily.live && f ? (f.closes || []).find(c => c.date === dates[last] && Number(c.close) > 0) : null;
    const before = ymd => {   // newest finished close at or before this date
      for (let k = 0; k < 6 && ymd; k++) {
        if (m.has(ymd)) return m.get(ymd);
        const x = new Date(`${ymd}T12:00:00Z`); x.setUTCDate(x.getUTCDate() - 1); ymd = x.toISOString().slice(0, 10);
      }
      return undefined;
    };
    const pxAt = i => {
      if (id === 'SPY') {
        if (i === 0) return Number(P.history?.[0]?.spy);
        const s = Number(daily.spy?.[i]);
        if (s > 0) return s;
        if (i === last && daily.live) return Number(P.quotes?.items?.find(q => q.symbol === 'SPY')?.price) || before(dates[i]);
        return before(dates[i]);
      }
      if (i === 0) return m.get(dates[1]) ?? m.get(dates[0]);
      if (i === last && liveBar) return Number(liveBar.close);
      return before(dates[i]);
    };
    const p0 = pxAt(0);
    const divs = id === 'SPY' && withDiv ? (P.dividends || []).filter(x => x.symbol === 'SPY' && x.ex_date > from && x.ex_date <= dates.at(-1)) : [];
    out[id] = dates.map((ymd, i) => {
      const px = pxAt(i);
      if (!(px > 0) || !(p0 > 0)) return null;
      const dps = divs.filter(x => x.ex_date <= ymd && i > 0).reduce((a, x) => a + Number(x.per_share), 0);
      return (px + dps) / p0;
    });
  }
  return out;
}
// Daily returns for each symbol on the dates where every listed symbol has a close (and the date
// before it), from `from` (YYYY-MM-DD) on. Returns { dates, rets: {sym: [...]} }.
export function alignedReturns(maps, syms, from = '0000-00-00') {
  const sets = syms.map(s => maps.get(s)).filter(Boolean);
  if (sets.length !== syms.length || !sets.length) return { dates: [], rets: Object.fromEntries(syms.map(s => [s, []])) };
  const dates = [...sets[0].keys()].filter(d => sets.every(m => m.has(d))).sort();
  const keep = dates.filter(d => d >= from);
  // no close inside the window: an empty window, not the whole history passed off as it
  if (!keep.length) return { dates: [], rets: Object.fromEntries(syms.map(s => [s, []])) };
  const start = Math.max(0, dates.indexOf(keep[0]) - 1);
  const ds = dates.slice(start);
  const rets = {};
  for (const s of syms) {
    const m = maps.get(s);
    rets[s] = ds.slice(1).map((d, i) => m.get(d) / m.get(ds[i]) - 1);
  }
  return { dates: ds.slice(1), rets };
}
// Correlation matrix (pairwise on the commonly aligned dates).
export function corrMatrix(rets, syms) {
  return syms.map(a => syms.map(b => (a === b ? 1 : correlation(rets[a], rets[b]))));
}
// Order symbols so correlated ones sit together: greedy nearest-neighbour chain from the symbol with the
// highest average correlation. Makes the heatmap's blocks visible without a clustering library.
export function corrOrder(syms, M) {
  if (syms.length < 3) return syms.map((_, i) => i);
  const avg = M.map(r => r.reduce((a, b) => a + (Number.isFinite(b) ? b : 0), 0));
  const left = new Set(syms.map((_, i) => i));
  let cur = avg.indexOf(Math.max(...avg));
  const order = [cur]; left.delete(cur);
  // A correlation that is NaN (a symbol with no variance or too few common closes) ranks last
  // instead of leaving best null, which then threw on M[null] and blanked the heatmap.
  const v = x => (Number.isFinite(x) ? x : -2);
  while (left.size) {
    let best = null, bv = -Infinity;
    for (const j of left) if (v(M[cur][j]) > bv) { bv = v(M[cur][j]); best = j; }
    order.push(best); left.delete(best); cur = best;
  }
  return order;
}

// A weighted basket's daily returns (fixed weights, rebalanced daily) from aligned returns.
export function basketReturns(rets, weights) {
  const syms = Object.keys(weights).filter(s => rets[s]);
  const w = syms.reduce((a, s) => a + weights[s], 0);
  const n = syms.length ? rets[syms[0]].length : 0;
  return Array.from({ length: n }, (_, i) => syms.reduce((a, s) => a + weights[s] / w * rets[s][i], 0));
}

// ---------- attribution ----------
// Linked contributions from index i0 (exclusive) to i1 (inclusive). Each day's contributions are
// scaled by the growth before that day inside the window, so they add up to the window's return:
//   C_s = sum_d c_s,d x G_(d-1),  G = prod (1 + r)   =>   sum_s C_s = G_i1 - 1  (exactly).
// contrib: {sym: [per-day contribution]}, ret: [per-day return]. Dividends go in as their own map.
export function linkedContrib(ret, contrib, i0, i1, divContrib = {}) {
  const out = {}, divs = {};
  let g = 1;
  for (const s of Object.keys(contrib)) out[s] = 0;
  for (const s of Object.keys(divContrib)) divs[s] = 0;
  for (let d = i0 + 1; d <= i1; d++) {
    for (const s of Object.keys(contrib)) out[s] += (contrib[s][d] || 0) * g;
    // dividends are earned on top of the price return; scale them like the rest
    for (const s of Object.keys(divContrib)) divs[s] += (divContrib[s][d] || 0) * g;
    g *= 1 + ret[d];
  }
  return { bySymbol: out, dividends: divs, total: g - 1 };
}

// Each holding's contribution to the club's return since Sept 22, dividends included, to the newest point (the live one when prices are newer than the last close)
// (the live point has no per-holding split). One figure for every page that shows it (overview table,
// allocation, holding page), matching performance.html's default ("Dividends" on) and the monthly
// report; the parts add up to the club's return with dividends. {} when there is no daily series.
export function sinceContrib(D) {
  if (!D) return {};
  const L = linkedContrib(D.ret, D.contrib, 0, D.ret.length - 1, D.divContrib || {});
  const out = {};
  for (const s of new Set([...Object.keys(L.bySymbol), ...Object.keys(L.dividends)])) out[s] = (L.bySymbol[s] || 0) + (L.dividends[s] || 0);
  return out;
}

// ---------- what-if ----------
// "If the S&P 500 moves m, beta says we move about beta x m." Also the spread of what actually happened
// on similar days, when given the club's and SPY's daily returns: days where SPY moved within `band` of m.
export function whatIf(beta, m, club = [], spy = [], band = 0.005) {
  const est = Number.isFinite(beta) ? beta * m : null;
  const similar = [];
  for (let i = 0; i < Math.min(club.length, spy.length); i++) if (Math.abs(spy[i] - m) <= band) similar.push(club[i]);
  similar.sort((a, b) => a - b);
  return { est, n: similar.length, lo: similar[0] ?? null, hi: similar.at(-1) ?? null, median: similar.length ? similar[Math.floor((similar.length - 1) / 2)] : null };
}

// ---------- projection cone ----------
// Lognormal range of outcomes over `years` for an expected annual return E (arithmetic) and annual
// volatility s: log growth ~ N((ln(1+E) - s^2/2) t, s^2 t). Percentiles at the usual z-scores.
export const Z = { p05: -1.6449, p10: -1.2816, p25: -0.6745, p50: 0, p75: 0.6745, p90: 1.2816, p95: 1.6449 };
export function cone(E, s, years) {
  const mu = Math.log(1 + E) - (s * s) / 2;
  const out = {};
  for (const [k, z] of Object.entries(Z)) out[k] = Math.exp(mu * years + z * s * Math.sqrt(years)) - 1;
  return out;
}
export function coneSeries(E, s, months = 12, steps = 24) {
  return Array.from({ length: steps + 1 }, (_, i) => ({ years: (months / 12) * (i / steps), ...cone(E, s, (months / 12) * (i / steps)) }));
}
// Probability the outcome after `years` is below `x` (e.g. 0 for "a loss").
export function probBelow(E, s, years, x = 0) {
  if (!(years > 0) || !(s > 0)) return NaN;
  const mu = (Math.log(1 + E) - (s * s) / 2) * years, sd = s * Math.sqrt(years);
  return normCdf((Math.log(1 + x) - mu) / sd);
}
// Abramowitz-Stegun 7.1.26 erf, |error| < 1.5e-7.
export function normCdf(z) {
  const t = 1 / (1 + 0.3275911 * Math.abs(z) / Math.SQRT2);
  const y = 1 - (((((1.061405429 * t - 1.453152027) * t) + 1.421413741) * t - 0.284496736) * t + 0.254829592) * t * Math.exp(-(z * z) / 2);
  return z >= 0 ? (1 + y) / 2 : (1 - y) / 2;
}

// ---------- dividends ----------
// Income by month (YYYY-MM of the pay date, or the ex-date when no pay date is listed).
export function incomeByMonth(rows, amountKey = 'amount') {
  const m = new Map();
  for (const r of rows) {
    const k = (r.pay_date || r.ex_date).slice(0, 7);
    m.set(k, (m.get(k) || 0) + Number(r[amountKey] || 0));
  }
  return [...m.entries()].sort(([a], [b]) => a.localeCompare(b)).map(([month, amount]) => ({ month, amount }));
}

// ---------- concentration ----------
// Top-n weight, Herfindahl index and its "effective number of holdings" (1 / HHI).
export function concentration(weights, n = 5) {
  const w = [...weights].sort((a, b) => b - a);
  const hhi = w.reduce((a, x) => a + x * x, 0);
  return { topN: w.slice(0, n).reduce((a, b) => a + b, 0), hhi, effective: hhi > 0 ? 1 / hhi : 0 };
}

// ---------- calendar months ----------
export function monthGrid(year, month) {
  // month 0-11. Weeks start Sunday. Returns weeks of {ymd|null}.
  const first = new Date(Date.UTC(year, month, 1)), days = new Date(Date.UTC(year, month + 1, 0)).getUTCDate();
  const cells = Array(first.getUTCDay()).fill(null);
  for (let d = 1; d <= days; d++) cells.push(`${year}-${String(month + 1).padStart(2, '0')}-${String(d).padStart(2, '0')}`);
  while (cells.length % 7) cells.push(null);
  const weeks = [];
  for (let i = 0; i < cells.length; i += 7) weeks.push(cells.slice(i, i + 7));
  return weeks;
}

// ---------- monthly returns (for the calendar heat row) ----------
export function monthlyReturns(dates, levels) {
  const out = [];
  let startLevel = levels[0], cur = dates[0].slice(0, 7);
  for (let i = 1; i < dates.length; i++) {
    const m = dates[i].slice(0, 7);
    if (m !== cur) {
      out.push({ month: cur, ret: levels[i - 1] / startLevel - 1 });
      startLevel = levels[i - 1]; cur = m;
    }
  }
  out.push({ month: cur, ret: levels.at(-1) / startLevel - 1, partial: true });
  return out;
}

// ---------- market part and own part ----------
// Over one period: a holding's return r, its beta b and the market's return m. The market part is b × m
// (what beta alone predicts); the holding's own part is everything else, r − b × m. Arithmetic split, so the
// two parts add up to r exactly. Over a long, volatile period the compounding cross-term ends up in the
// own part; the page says so.
export function marketSplit(r, b, m) {
  if (!Number.isFinite(r) || !Number.isFinite(b) || !Number.isFinite(m)) return null;
  return { total: r, market: b * m, own: r - b * m };
}

// ---------- "moves together" groups ----------
// Average-linkage agglomerative clustering on a correlation matrix: repeatedly merge the two groups with
// the highest average pairwise correlation while it is at least `threshold`. Returns groups of indices
// (largest first, singletons last) with their average inner correlation. Purely from prices: no labels.
export function corrClusters(M, threshold = 0.5) {
  let groups = M.map((_, i) => [i]);
  const link = (a, b) => { let s = 0, n = 0; for (const i of a) for (const j of b) if (Number.isFinite(M[i][j])) { s += M[i][j]; n++; } return n ? s / n : -Infinity; };
  for (;;) {
    let best = null, bv = -Infinity;
    for (let x = 0; x < groups.length; x++) for (let y = x + 1; y < groups.length; y++) { const v = link(groups[x], groups[y]); if (v > bv) { bv = v; best = [x, y]; } }
    if (!best || bv < threshold) break;
    const [x, y] = best;
    groups = [...groups.filter((_, k) => k !== x && k !== y), [...groups[x], ...groups[y]]];
  }
  const inner = g => {
    if (g.length < 2) return null;
    let s = 0, n = 0;
    for (const i of g) for (const j of g) if (i < j && Number.isFinite(M[i][j])) { s += M[i][j]; n++; }
    return n ? s / n : null;
  };
  return groups.map(g => ({ members: [...g].sort((a, b) => a - b), avg: inner(g) })).sort((a, b) => b.members.length - a.members.length || (b.avg ?? 0) - (a.avg ?? 0));
}

// ---------- one day (day.html) ----------
// The daily series' point 0 is the statement (9:45 AM ET, Sept 22) and point 1 the Sept 22 close, so both
// carry the date 2026-09-22. A day is a point i >= 1: its move runs from point i-1 to point i, so day 1
// (Sept 22) runs from the statement to that close.
// The days of the series, oldest first: one index per date (its last point), never point 0.
export function dayIndices(dates) {
  const out = [];
  for (let i = 1; i < (dates?.length || 0); i++) if (dates[i + 1] !== dates[i]) out.push(i);
  return out;
}
// The day to show for `ymd`: the day with that date, else the last day before it (a weekend, a holiday),
// else the first day. -1 when there are no days.
export function dayIndex(days, dates, ymd) {
  if (!days.length) return -1;
  let best = days[0];
  for (const i of days) if (dates[i] <= ymd) best = i;
  return best;
}

// One day, holding by holding. D: dailyFrom(); i: a day. opts.traded: symbols with a trade that day;
// opts.move(s): the stock's own move that day from its saved closes or quotes, or null.
//   contrib: price contribution in points of the club's return (D.contrib): the holding's gain or loss that
//     day, shares bought or sold that day included, over the money at work that morning (previous value +
//     money a trade moved in). The rows add up to D.ret[i], the club's price return, exactly.
//   div: dividends that went ex that day (D.divContrib), apart from the price return; total = contrib + div
//   w0, w1: weight at the start of the day (previous close, or the statement) and at its close
//   move: the stock's own move. For a holding held at the start with no trade that day, from the same
//     closes the daily series used: contrib x money at work / (w0 x previous value), so its sign always
//     agrees with its contribution. Otherwise (a trade that day, not held at the start, the live point whose
//     contributions are scaled) opts.move(s).
//   dollars: total x the money at work that morning. tools/daily.py sets r = value / (previous value +
//     money a trade moved in) - 1, so that money is value / (1 + r); full payload only
// Rows held at either end of the day, or with any contribution; biggest total first.
export function dayBreakdown(D, i, { move = () => null, traded = new Set() } = {}) {
  if (!D || !Number.isInteger(i) || i < 1 || i >= (D.ret?.length || 0)) return null;
  const ret = Number(D.ret[i]) || 0, v = D.value ? Number(D.value[i]) : NaN, v0 = D.value ? Number(D.value[i - 1]) : NaN;
  const base = Number.isFinite(v) && 1 + ret > 0 ? v / (1 + ret) : null;
  const scale = base !== null && v0 > 0 ? base / v0 : 1;   // money at work / previous value (1 + flow / value)
  const live = !!D.live && i === D.ret.length - 1;
  const syms = new Set([...Object.keys(D.contrib || {}), ...Object.keys(D.divContrib || {})]);
  const rows = [];
  for (const s of syms) {
    const c = Number(D.contrib?.[s]?.[i]) || 0, dv = Number(D.divContrib?.[s]?.[i]) || 0;
    const w0 = Number(D.weight?.[s]?.[i - 1]) || 0, w1 = Number(D.weight?.[s]?.[i]) || 0;
    if (!w0 && !w1 && !c && !dv) continue;
    let m = w0 > 0 && !traded.has(s) && !live ? c * scale / w0 : move(s);
    if (!Number.isFinite(m)) m = null;
    rows.push({ symbol: s, contrib: c, div: dv, total: c + dv, w0, w1, move: m, dollars: base === null ? null : (c + dv) * base });
  }
  rows.sort((x, y) => y.total - x.total || x.symbol.localeCompare(y.symbol));
  const div = rows.reduce((a, r) => a + r.div, 0);
  return { i, date: D.dates[i], ret, div, total: ret + div, base, dollars: base === null ? null : (ret + div) * base,
    value: base === null ? null : v, rows };
}
