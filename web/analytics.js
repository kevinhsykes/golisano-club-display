// Portfolio analytics for the web pages: ranges, drawdown, volatility, correlation, attribution,
// what-if and the projection cone. Pure functions over plain arrays, no DOM, so test/analytics.test.mjs
// checks each one against numbers worked out by hand. Every method here is also stated in words on
// methods.html; keep the two in step.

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
    flow: d.flow ? d.flow.map(Number) : null,
    contrib: Object.fromEntries(Object.entries(d.contrib || {}).map(([s, v]) => [s, [...v]])),
    divContrib: Object.fromEntries(Object.entries(d.div_contrib || {}).map(([s, v]) => [s, [...v]])),
    weight: d.weight || {},
  };
  if (live && live.t > out.t.at(-1) + 60000 && Number.isFinite(live.twr)) {
    const prev = out.twr.at(-1);
    out.t.push(live.t); out.dates.push(live.ymd || out.dates.at(-1));
    out.ret.push((1 + live.twr) / (1 + prev) - 1);
    out.twr.push(live.twr);
    out.twrTotal.push(Number.isFinite(live.twrTotal) ? live.twrTotal : (1 + out.twrTotal.at(-1)) * (1 + live.twr) / (1 + prev) - 1);
    if (out.value) out.value.push(live.value ?? null);
    if (out.flow) out.flow.push(0);
    if (out.index) out.index.push(live.index ?? null);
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
// files: {sym: {closes: [{date, close}]}} -> Map(sym -> Map(date -> close))
export function closeMaps(files) {
  const m = new Map();
  for (const [s, f] of Object.entries(files)) {
    if (f && Array.isArray(f.closes)) m.set(s, new Map(f.closes.filter(c => c.close > 0).map(c => [c.date, Number(c.close)])));
  }
  return m;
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
// carry the date 2026-09-22. A day is a point i >= 1: its move runs from point i-1 to point i, and day 1
// (Sept 22) runs from the statement to that close. The index of the day for `ymd`: the last point with that
// date, never 0; for a date with no point (a weekend, a holiday, a typo), the last day before it, else day 1.
export function dayIndex(dates, ymd) {
  if (!Array.isArray(dates) || dates.length < 2) return -1;
  let best = -1;
  for (let i = 1; i < dates.length; i++) if (dates[i] <= ymd) best = i;
  return best === -1 ? 1 : best;
}
// The days of the series, oldest first: one index per date (the last point of a date), never point 0.
export function dayIndices(dates) {
  const out = [];
  for (let i = 1; i < (dates?.length || 0); i++) if (dates[i + 1] !== dates[i]) out.push(i);
  return out;
}

// One day, holding by holding. D: dailyFrom(); i: a day (dayIndex). closes: Map(sym -> Map(date -> close))
// from closeMaps(), for each holding's own move that day; without a close (or on Sept 22, which starts at
// the statement's market values) the move is contribution / weight at the start of the day, which is the
// same number for a holding with no trade that day.
//   contrib: price contribution (pts of the club's return; the rows add up to D.ret[i] exactly)
//   div: dividend contribution on an ex-date; total = contrib + div
//   w0, w1: weight at the start (previous close or the statement) and at the end of the day
//   dollars: total x the money at work that morning (previous value + money a trade moved in), full payload only
// Rows held at either end of the day, or with any contribution; biggest contribution first.
export function dayBreakdown(D, i, closes = null) {
  if (!D || !(i >= 1) || i >= D.ret.length) return null;
  const base = D.value ? (Number(D.value[i - 1]) || 0) + (D.flow ? Number(D.flow[i]) || 0 : 0) : null;
  const syms = new Set([...Object.keys(D.contrib || {}), ...Object.keys(D.divContrib || {})]);
  const rows = [];
  for (const s of syms) {
    const c = Number(D.contrib?.[s]?.[i]) || 0, dv = Number(D.divContrib?.[s]?.[i]) || 0;
    const w0 = Number(D.weight?.[s]?.[i - 1]) || 0, w1 = Number(D.weight?.[s]?.[i]) || 0;
    if (!w0 && !w1 && !c && !dv) continue;
    let move = null;
    const m = closes?.get?.(s), a = D.dates[i - 1], b = D.dates[i];
    if (i > 1 && m && m.get(a) > 0 && m.get(b) > 0) move = m.get(b) / m.get(a) - 1;
    else if (w0 > 0) move = c / w0;
    rows.push({ symbol: s, contrib: c, div: dv, total: c + dv, w0, w1, move, dollars: base === null ? null : (c + dv) * base });
  }
  rows.sort((x, y) => y.total - x.total || x.symbol.localeCompare(y.symbol));
  const ret = Number(D.ret[i]) || 0, div = rows.reduce((a, r) => a + r.div, 0);
  return { i, date: D.dates[i], ret, div, total: ret + div, base, dollars: base === null ? null : (ret + div) * base,
    valueEnd: base === null ? null : base * (1 + ret), rows };
}

// Up, down and flat counts of the holdings held at the start of the day (by their own move).
export function breadth(rows, eps = 5e-5) {
  const held = rows.filter(r => r.w0 > 0 && Number.isFinite(r.move));
  return { up: held.filter(r => r.move > eps).length, down: held.filter(r => r.move < -eps).length,
    flat: held.filter(r => Math.abs(r.move) <= eps).length, n: held.length };
}

// Rows summed by a key (sector, super sector): [{ key, value, w0, n, symbols }], biggest value first.
export function groupRows(rows, keyOf, valueOf = r => r.total) {
  const m = new Map();
  for (const r of rows) {
    const k = keyOf(r);
    const g = m.get(k) || { key: k, value: 0, w0: 0, n: 0, symbols: [] };
    g.value += valueOf(r); g.w0 += r.w0 || 0; g.n++; g.symbols.push(r.symbol);
    m.set(k, g);
  }
  return [...m.values()].sort((a, b) => b.value - a.value || String(a.key).localeCompare(String(b.key)));
}

// Where day i ranks among the given days by value (1 = the highest): { rank, of, fromTop, fromBottom }.
// Ties share the better rank.
export function rankAmong(values, days, i) {
  const v = values[i];
  if (!Number.isFinite(v) || !days.includes(i)) return null;
  const higher = days.filter(k => values[k] > v).length, lower = days.filter(k => values[k] < v).length;
  return { rank: higher + 1, of: days.length, fromTop: higher + 1, fromBottom: lower + 1 };
}
export const ordinal = n => {
  const k = Math.abs(n) % 100, e = k >= 11 && k <= 13 ? 'th' : ({ 1: 'st', 2: 'nd', 3: 'rd' }[k % 10] || 'th');
  return `${n}${e}`;
};

// How many days in a row, ending with day i, `test(k)` held (scanning back through `days`, oldest first).
export function streak(days, i, test) {
  let n = 0;
  for (let p = days.indexOf(i); p >= 0 && test(days[p]); p--) n++;
  return n;
}

// Day returns of a level series on each day of the daily series: lv[i] / lv[i-1] - 1 (null when missing).
export const dayReturns = lv => lv.map((x, i) => (i && x > 0 && lv[i - 1] > 0 ? x / lv[i - 1] - 1 : null));

// The trading days in calendar weeks, Monday to Friday, for a heat calendar: [{ monday, days: [ymd x 5] }].
// Every weekday from the week of the first date to the week of the last is listed; the page colours the
// ones it has data for and greys holidays.
export function weekRows(firstYmd, lastYmd) {
  if (!firstYmd || !lastYmd || lastYmd < firstYmd) return [];
  const day = ymd => new Date(`${ymd}T12:00:00Z`);
  const iso = d => d.toISOString().slice(0, 10);
  const start = day(firstYmd); start.setUTCDate(start.getUTCDate() - ((start.getUTCDay() + 6) % 7));
  const out = [];
  for (const d = start; iso(d) <= lastYmd; d.setUTCDate(d.getUTCDate() + 7)) {
    const days = [0, 1, 2, 3, 4].map(k => { const x = new Date(d); x.setUTCDate(x.getUTCDate() + k); return iso(x); });
    out.push({ monday: days[0], days });
  }
  return out;
}

// The public payload has no daily series: the club's day moves come from its saved closing snapshots
// (history[], kind 'close', the last one of each date), chained from the statement. Approximate: a snapshot
// is a few minutes after the bell, not the official close. A day counts only when the point before it is the
// close of the trading day before (tradingDays: sorted dates, e.g. SPY's closes) or the statement that same
// morning; otherwise its return is null (a gap in the saved snapshots). Returns { dates, t, twr, ret }.
export function dailyFromHistory(history, tradingDays = null) {
  const pts = [];
  for (const h of history || []) {
    if (h.kind !== 'statement' && h.kind !== 'close') continue;
    const p = { date: h.date, t: Date.parse(h.as_of_utc), twr: Number(h.twr), kind: h.kind };
    if (!Number.isFinite(p.twr)) continue;
    if (h.kind === 'close' && pts.at(-1)?.kind === 'close' && pts.at(-1).date === h.date) pts[pts.length - 1] = p;
    else pts.push(p);
  }
  if (pts.length < 2) return null;
  const prevDay = ymd => { let b = null; for (const d of tradingDays || []) { if (d < ymd) b = d; else break; } return b; };
  const ok = k => !tradingDays || (pts[k - 1].kind === 'statement' ? pts[k - 1].date === pts[k].date : pts[k - 1].date === prevDay(pts[k].date));
  return { dates: pts.map(p => p.date), t: pts.map(p => p.t), twr: pts.map(p => p.twr),
    ret: pts.map((p, k) => (k ? (ok(k) ? (1 + p.twr) / (1 + pts[k - 1].twr) - 1 : null) : 0)), approx: true };
}
