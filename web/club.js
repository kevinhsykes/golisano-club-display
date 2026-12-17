// Portfolio-level numbers several pages share: headline returns, the daily series with a live point,
// benchmark lines, upcoming events and grouping. Built on core.js (TV and web) and analytics.js.
import { calendarEvents, upcomingEvents, compute, totalGain, sinceStatement, spySinceStatement, sinceTotal, spyTotal, dividendTotals, newestQuote, etParts, fmtShortDate, positionChart, fmtPrice } from './core.js';
import { dailyFrom, prevTradingDay } from './analytics.js';
import { timeChart } from './charts.js';
import { histories, computeBase, dollarsShown, now } from './site.js';

// Everything a page usually needs, computed once.
export function summary(P) {
  const b = computeBase(P), d = dollarsShown(P);
  const S = compute(b);
  const tg = totalGain(b, S), dv = dividendTotals(b);
  const club = sinceTotal(b, S), clubPrice = sinceStatement(b, S), spy = spyTotal(b), spyPrice = spySinceStatement(b);
  const cash = d && P.cash ? Number(P.cash.balance) : null;
  const beta = b.risk?.portfolio_beta ? Number(b.risk.portfolio_beta) : null;
  const tNow = newestQuote(P.quotes.items);
  const spyQ = P.quotes.items.find(q => q.symbol === 'SPY');
  const daily = dailyFrom(b, { t: tNow, ymd: etParts(new Date(tNow)).ymd, twr: clubPrice, twrTotal: club, value: S.total,
    usd: d ? S.dayChange : null, spy: spyQ ? Number(spyQ.price) : null, spyPrev: spyQ ? Number(spyQ.previous_close) : null,
    prevYmd: prevTradingDay(etParts(new Date(tNow)).ymd, b.calendar?.weekday_holidays || []),
    moves: Object.fromEntries(P.quotes.items.map(q => [q.symbol, Number(q.price) / Number(q.previous_close) - 1])),
    index: b.statement?.units_value ? S.total / Number(b.statement.units_value) * 100 : null });
  return { b, d, S, tg, dv, club, clubPrice, spy, spyPrice, cash, beta, tNow, daily };
}

export const BENCH = [
  { id: 'SPY', name: 'S&P 500', short: 'S&P 500', cls: 's-spy', note: 'SPY' },
  { id: 'QQQ', name: 'Nasdaq-100', short: 'Nasdaq-100', cls: 's-qqq', note: 'QQQ, price only' },
  { id: 'IWM', name: 'Russell 2000', short: 'Russell 2000', cls: 's-iwm', note: 'IWM small companies, price only' },
  { id: 'RSP', name: 'S&P 500 equal weight', short: 'S&P equal wt', cls: 's-rsp', note: 'RSP, price only' },
];

// The first point is the baseline. Only later ex-dates change the return in this range.
export function spyDividends(P, from, through) {
  return (P.dividends || []).filter(x => x.symbol === 'SPY' && x.ex_date > from && x.ex_date <= through);
}

// Growth levels (1 = start) for each benchmark on the daily series' points. Point 0 is the statement
// (9:45 AM Sept 22): SPY uses the statement's SPY price; the others have no price for that minute, so
// they start at the Sept 22 close. SPY with dividends adds each dividend per share on its ex-date.
export async function benchLevels(P, daily, ids, withDiv, from = daily.dates[0]) {
  const files = await histories(ids);
  const out = {};
  for (const id of ids) {
    const f = files[id];
    if (!f) continue;
    const m = new Map(f.closes.map(c => [c.date, Number(c.close)]));
    const dates = daily.dates;
    const pxAt = i => {
      if (id === 'SPY' && i === 0) return Number(P.history[0].spy);
      if (i === dates.length - 1 && daily.live && id === 'SPY') return Number(P.quotes.items.find(q => q.symbol === 'SPY')?.price) || m.get(dates[i]);
      if (i === 0) return m.get(dates[1]) ?? m.get(dates[0]);
      // newest close at or before this date
      let ymd = dates[i];
      for (let k = 0; k < 5 && !m.has(ymd); k++) { const x = new Date(`${ymd}T12:00:00Z`); x.setUTCDate(x.getUTCDate() - 1); ymd = x.toISOString().slice(0, 10); }
      return m.get(ymd);
    };
    const p0 = pxAt(0);
    const divs = id === 'SPY' && withDiv ? spyDividends(P, from, dates.at(-1)) : [];
    out[id] = dates.map((ymd, i) => {
      const px = pxAt(i);
      if (!(px > 0) || !(p0 > 0)) return null;
      const dps = divs.filter(x => x.ex_date <= ymd && i > 0).reduce((a, x) => a + Number(x.per_share), 0);
      return (px + dps) / p0;
    });
  }
  return out;
}

// Upcoming events: declared dividends the club is owed (pay date ahead), plus the calendar file from
// tools/snapshot_calendar.py when the build carries it (issue #42: events[] with symbol, type
// earnings|ex_dividend, date, time, confirmed, amount, source_url). Missing data: an empty list.
export { calendarEvents };
export function upcoming(P, days = 60) { return upcomingEvents(P, etParts(now()).ymd, days); }
export function nextEx(P, sym) {
  const today = etParts(now()).ymd;
  return calendarEvents(P).filter(e => e.symbol === sym && e.type === 'ex_dividend' && e.date >= today).sort((a, b) => a.date.localeCompare(b.date))[0] || null;
}
export function nextEarnings(P, sym) {
  const today = etParts(now()).ymd;
  return calendarEvents(P).filter(e => e.symbol === sym && e.type === 'earnings' && e.date >= today).sort((a, b) => a.date.localeCompare(b.date))[0] || null;
}

// Grouping: the sourced GICS sector from issue #41 when present; the sourced industry (instrument
// profiles, from each company's 10-K) otherwise; funds get their own group.
export const sectorOf = h => h.sector || (h.type === 'etf' ? 'Fund' : 'Unclassified');
export const industryOf = h => (h.type === 'etf' ? 'Fund' : h.industry || 'Unclassified');
export const groupOf = (h, by) => (by === 'sector' ? sectorOf(h) : by === 'industry' ? industryOf(h) : '');
export const hasSectors = P => P.holdings.some(h => h.sector);

// Sector colours (decision D13, issue #92). A colour says how a sector moves with the economy, using
// Morningstar's three super sectors applied to the GICS sector names; the sector's own name is always
// printed beside it. Fund (SPY) is a neutral slate: it holds every sector. Colours live in site.css
// (--sec-cyclical, --sec-sensitive, --sec-defensive, --sec-fund).
export const SUPER_SECTORS = {
  cyclical: ['Consumer Discretionary', 'Financials', 'Materials', 'Real Estate'],
  sensitive: ['Communication Services', 'Energy', 'Industrials', 'Information Technology'],
  defensive: ['Consumer Staples', 'Health Care', 'Utilities'],
};
export const SUPER_LABEL = { cyclical: 'Cyclical', sensitive: 'Sensitive', defensive: 'Defensive', fund: 'Fund' };
export const SUPER_SOURCE = 'https://www.morningstar.com/investing-terms/super-sector';
const SUPER_OF = Object.fromEntries(Object.entries(SUPER_SECTORS).flatMap(([k, names]) => names.map(n => [n, k])));
/** 'cyclical' | 'sensitive' | 'defensive' | 'fund' | null (no sector yet) */
export const superOf = sector => SUPER_OF[sector] || (sector === 'Fund' ? 'fund' : null);
/** A small square in the sector's colour. Screen readers hear the super sector; the sector name sits beside it. */
export const secSwatch = sector => {
  const k = superOf(sector);
  return k ? `<i class="secsw sec-${k}" role="img" aria-label="${SUPER_LABEL[k]}"></i>` : '<i class="secsw sec-none" aria-hidden="true"></i>';
};
/** The key under a sector view: one swatch per colour, with what it means. */
export const secLegend = (kinds = ['cyclical', 'sensitive', 'defensive', 'fund']) => kinds.map(k =>
  `<span><i class="secsw sec-${k}" aria-hidden="true"></i>${SUPER_LABEL[k]}</span>`).join('');

export const ymdLabel = ymd => fmtShortDate(Date.parse(`${ymd}T16:00:00Z`));
export const sym = s => s.replace('/', '.');

// ---------- month calendar ----------
// events: [{ date: 'YYYY-MM-DD', kind: 'ex'|'pay'|'earn'|'trade', label, title?, href? }]
import { monthGrid } from './analytics.js';
import { etParts as _et } from './core.js';
export function renderMonth(host, ym, events, cal) {
  const [y, m] = ym.split('-').map(Number);
  const today = _et(now()).ymd;
  const by = new Map();
  for (const e of events) { if (!by.has(e.date)) by.set(e.date, []); by.get(e.date).push(e); }
  const dows = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'];
  const esc2 = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  let h = `<div class="cal" role="grid" aria-label="${esc2(new Intl.DateTimeFormat('en-US', { month: 'long', year: 'numeric', timeZone: 'UTC' }).format(Date.UTC(y, m - 1, 15)))}">${dows.map(d => `<div class="dow">${d}</div>`).join('')}`;
  for (const wk of monthGrid(y, m - 1)) for (const d of wk) {
    if (!d) { h += '<div class="d off"></div>'; continue; }
    const wd = new Date(`${d}T12:00:00Z`).getUTCDay();
    const holiday = cal?.weekday_holidays?.includes(d), early = cal?.early_closes?.[d];
    const evs = by.get(d) || [];
    h += `<div class="d ${d === today ? 'today' : ''} ${wd % 6 === 0 || holiday ? 'closed' : ''}" role="gridcell"><span class="n">${Number(d.slice(8))}</span>
      ${evs.map(e => `<a class="ev ${e.kind}" ${e.href ? `href="${esc2(e.href)}"` : 'tabindex="0" role="note"'} title="${esc2(e.title || e.label)}" aria-label="${esc2(e.title || e.label)}">${esc2(e.label)}</a>`).join('')}</div>`;
  }
  host.innerHTML = h + '</div>';
}
export function shiftMonth(ym, k) {
  const [y, m] = ym.split('-').map(Number);
  const d = new Date(Date.UTC(y, m - 1 + k, 15));
  return d.toISOString().slice(0, 7);
}

// Start of the "Since Sept 22" price charts: the day before the statement, so Sept 22 has a point.
export const SINCE_START = Date.parse('2026-09-21T00:00:00Z');

// A holding's daily closes from `from` on, with our average cost as a step line and buy/sell
// markers. The holding page and the open row of the overview's holdings table both draw it.
// hist: saved daily closes (site.js history()); row: the holding from summary(), or null for a sold
// symbol; livePx: the newest quote, added as a last point when it is newer than the last close.
export function priceChart(host, { P, symbol, row, hist, livePx, from, showAvg = true, showTr = true, height }) {
  if (!hist) { host.innerHTML = '<p class="note">No saved price history for this symbol.</p>'; return; }
  const trades = (P.trades || []).filter(t => t.symbol === symbol);
  const pc = positionChart(hist.closes, row || { symbol, avg_cost_steps: [] }, trades);
  const last = pc.pts.at(-1)?.t || Date.now();
  const pts = pc.pts.filter(p => p.t >= from);
  if (!pts.length) { host.innerHTML = '<p class="note">No saved prices in this range.</p>'; return; }
  if (livePx > 0 && newestQuote(P.quotes.items) > last + 3600e3) pts.push({ t: newestQuote(P.quotes.items), y: livePx });
  const markers = showTr ? pc.markers.filter(m => m.t >= from).map(m => ({ ...m, kind: m.type, label: `${m.type === 'buy' ? 'Bought' : 'Sold'} at ${m.estimated ? '~' : ''}$${fmtPrice(m.y)}`, sub: fmtShortDate(m.t) })) : [];
  const steps = row && showAvg ? pc.steps.map(s => ({ ...s, t: Math.max(s.t, pts[0].t) })) : [];
  timeChart(host, {
    series: [{ id: 'px', name: sym(symbol), cls: 's-px', area: true, width: 2, points: pts, label: `$${fmtPrice(pts.at(-1).y)}` }],
    markers, steps, costFill: steps.length > 0, stepLabel: steps.length ? `$${fmtPrice(Number(row.avg_cost))}` : null,
    yFmt: v => `$${v >= 1000 ? v.toFixed(0) : v.toFixed(v < 20 ? 2 : 0)}`, tipFmt: v => `$${fmtPrice(v)}`, height,
    tipExtra: t => {
      if (!steps.length) return [];
      const st = pc.steps.filter(s => s.t <= t && s.y !== null).at(-1);
      return st ? [{ key: 's-gold', label: 'our average cost then', value: `$${fmtPrice(st.y)}` }] : [];
    },
  });
}

// ---------- pitches (data/source/pitches.json; a member is named only with their own consent, D14) ----------
// "A", "A and B", "A, B and C"
export const joinNames = ns => (ns.length < 2 ? ns[0] || '' : `${ns.slice(0, -1).join(', ')} and ${ns.at(-1)}`);
export const pitchedBy = p => (p.presenters?.length ? `Pitched by ${joinNames(p.presenters.map(w => w.name))}` : 'Presenters not named');
// Newest price per symbol: holdings (moved by live quotes), then sold symbols still priced, then the saved quotes.
export function pitchPrices(P, S) {
  const m = new Map((P.quotes?.items || []).map(q => [q.symbol, Number(q.price)]));
  for (const w of P.watch || []) if (Number(w.price) > 0) m.set(w.symbol, Number(w.price));
  for (const r of S.rows) m.set(r.symbol, r.price);
  return m;
}
// How a pitched holding has done since the club's start point (pitch.since, build.py pitches_block): the stock
// and SPY over the same span, price only. Per holding: this is not a ranking of members.
export function pitchOutcome(p, prices) {
  const s = p.since;
  if (!s) return null;
  const r = (now, p0) => (now > 0 && Number(p0) > 0 ? now / Number(p0) - 1 : null);
  const stock = r(prices.get(p.symbol), s.price), spy = r(prices.get('SPY'), s.spy_price);
  return { ...s, stock, spy, diff: stock === null || spy === null ? null : stock - spy,
    label: s.basis === 'first_buy' ? `since the buy on ${ymdLabel(s.date)}` : `since the ${ymdLabel(s.date)} statement` };
}
