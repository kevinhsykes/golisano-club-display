// Shared data, market-clock, math and formatting for the TV and Canvas views.
// No dependencies; runs in any current browser (Chromium kiosk, Fire TV, Canvas iframe).

export const ET = 'America/New_York';
const STALE_OPEN_MINUTES = 30;
export const STALE_SYMBOL_MINUTES = 90; // a single quote older than this during the session flags the board

export async function fetchJson(url, timeoutMs = 20000) {
  const signal = typeof AbortSignal !== 'undefined' && AbortSignal.timeout ? AbortSignal.timeout(timeoutMs) : undefined;
  const res = await fetch(url, { cache: 'no-store', signal });
  if (!res.ok) throw new Error(`${url}: HTTP ${res.status}`);
  return res.json();
}

// The deployed build id (web/version.json, written by build.py). Pages fetch it at boot and again
// on every poll; a changed id means a new deploy, and the page reloads itself to pick it up.
export async function fetchVersion() {
  try { return await fetchJson('version.json', 10000); } catch { return null; }
}
export function buildChanged(boot, now) {
  return !!(boot && now && boot.build && now.build && boot.build !== now.build);
}

// Merge a complete portfolio-quotes.v1 snapshot over the payload's quotes.
// An incomplete or older snapshot is ignored so the last good prices stay up.
export function mergeQuotes(payload, snap) {
  if (!snap || snap.schema !== 'portfolio-quotes.v1' || !Array.isArray(snap.quotes)) return false;
  const need = new Set(payload.holdings.map(h => h.symbol));
  const got = new Map(snap.quotes.map(q => [q.symbol, q]));
  for (const s of need) {
    const q = got.get(s);
    if (!q || !(Number(q.price) > 0) || !(Number(q.previous_close) > 0) || !q.provider_update_at_utc) return false;
  }
  if (newestQuote(snap.quotes) <= newestQuote(payload.quotes.items)) return false;
  payload.quotes = { collected_at_utc: snap.collected_at_utc, items: [...need].map(s => got.get(s)), meta: snap.meta || null };
  return true;
}

// "Prices delayed 15 minutes · Data provided by X" — exchanges require the delay notice
// at or near the top of every display, and on tickers at least every 90 seconds.
export const SAVED_NOTICE = 'Saved prices, not a live feed';
export function delayNotice(payload) {
  const meta = payload?.quotes?.meta;
  if (!meta) return SAVED_NOTICE;
  const delay = meta.delay_minutes ? `Prices delayed ${meta.delay_minutes} minutes` : 'Real-time prices';
  const scope = meta.market_scope === 'partial' ? ' · not sourced from all markets' : '';
  return `${delay}${scope} · ${meta.attribution}`;
}

export const newestQuote = items => Math.max(...items.map(q => Date.parse(q.provider_update_at_utc)));
export const oldestQuote = items => Math.min(...items.map(q => Date.parse(q.provider_update_at_utc)));

// The line under the top bar on every web page. It always starts with the notice (README,
// "Display rules"; decision D7), then how old the prices are, then the quote times when there are any.
// n is priceNotice()'s result, or null before the data has loaded.
export function noticeLine(payload, n) {
  const parts = [delayNotice(payload)];
  if (n) parts.push(n.tone === 'alarm' ? 'not updating' : n.text);
  const items = (payload?.quotes?.items || []).filter(q => Number.isFinite(Date.parse(q.provider_update_at_utc)));
  if (items.length) parts.push(`quotes ${fmtTime(oldestQuote(items))}–${fmtTime(newestQuote(items))}, ${fmtDay(newestQuote(items))}`);
  return parts.join(' · ');
}
// The alarm banner keeps the notice too: "Saved prices, not a live feed. Prices stopped updating…".
export const alarmText = (payload, n) => `${delayNotice(payload)}. ${n.text}`;

// ---------- market clock (NYSE regular session, holidays from exchange_calendars) ----------

export function etParts(date) {
  const f = new Intl.DateTimeFormat('en-US', {
    timeZone: ET, hourCycle: 'h23', year: 'numeric', month: '2-digit', day: '2-digit',
    hour: '2-digit', minute: '2-digit',
  });
  const p = Object.fromEntries(f.formatToParts(date).map(x => [x.type, x.value]));
  return { ymd: `${p.year}-${p.month}-${p.day}`, minutes: Number(p.hour) * 60 + Number(p.minute) };
}

const weekday = ymd => new Date(`${ymd}T12:00:00Z`).getUTCDay();
const shiftDay = (ymd, n) => {
  const d = new Date(`${ymd}T12:00:00Z`);
  d.setUTCDate(d.getUTCDate() + n);
  return d.toISOString().slice(0, 10);
};
const isSession = (ymd, cal) => weekday(ymd) % 6 !== 0 && !cal.weekday_holidays.includes(ymd);
const closeAt = (ymd, cal) => {
  const t = cal.early_closes[ymd];
  return t ? Number(t.slice(0, 2)) * 60 + Number(t.slice(3)) : 16 * 60;
};

function previousSession(day, cal) {
  let d = shiftDay(day, -1);
  while (!isSession(d, cal)) d = shiftDay(d, -1);
  return d;
}

export function marketStatus(now, cal) {
  const { ymd, minutes } = etParts(now);
  const session = isSession(ymd, cal);
  const open = 9 * 60 + 30;
  const close = closeAt(ymd, cal);
  let state = 'closed';
  if (session && minutes >= 4 * 60 && minutes < open) state = 'pre';
  else if (session && minutes >= open && minutes < close) state = 'open';
  else if (session && minutes >= close && minutes < 20 * 60) state = 'after';

  // Most recent session whose regular close has already happened.
  const last = session && minutes >= close ? ymd : previousSession(ymd, cal);
  return {
    state, ymd,
    holiday: !session && weekday(ymd) % 6 !== 0,
    earlyClose: cal.early_closes[ymd] || null,
    lastClosedSession: last,
    lastClosedAt: closeAt(last, cal),
    calendarKnown: ymd >= cal.range[0] && ymd <= cal.range[1],
  };
}

const staleLimit = delayMinutes => (delayMinutes ? delayMinutes + 15 : STALE_OPEN_MINUTES);
const prevWeekday = ymd => { let d = shiftDay(ymd, -1); while (weekday(d) % 6 === 0) d = shiftDay(d, -1); return d; };
const EARLIEST_CLOSE = 12 * 60 + 45;   // a saved price at or after 12:45 PM can be a 1 PM early close

// After the calendar file runs out (issue #47), every weekday looks like a full trading day. Prices that
// stopped the way a holiday or an early close stops them are then read as the market having closed:
// "Market closed" and "Closing prices" instead of a red alarm or a "before the close" note.
//   holiday:     the newest price is the close of the weekday before the day in question;
//   early close: the newest price is from that day, at or after 12:45 PM, and no newer one came.
// Anything else (a stop in the morning, or prices more than a day old) stays as it was, so an outage
// still shows. Inside the calendar's range nothing changes.
export function seenStatus(status, items, now, delayMinutes = 0) {
  if (status.calendarKnown || !items?.length) return status;
  const newest = newestQuote(items);
  const { ymd: qd, minutes: qm } = etParts(new Date(newest));
  if (qm < EARLIEST_CLOSE) return status;
  const open = status.state === 'open';
  const day = open ? status.ymd : status.lastClosedSession;   // the session whose close is in question
  const quiet = (now - newest) / 60000 > staleLimit(delayMinutes);
  const nowMin = etParts(now).minutes;
  let closed = null;
  if (qd === day && qm < 16 * 60 && (!open || quiet)) closed = { lastClosedSession: day, lastClosedAt: qm };
  else if (qd === prevWeekday(day) && (!open || nowMin >= 9 * 60 + 30 + staleLimit(delayMinutes)))
    closed = { lastClosedSession: qd, lastClosedAt: Math.min(qm, 16 * 60) };
  if (!closed) return status;
  // An early close today reads "After hours" until 8 PM, as on a known early-close day; a holiday reads "Market closed".
  const state = closed.lastClosedSession === status.ymd ? (nowMin < 20 * 60 ? 'after' : 'closed')
    : open || status.state === 'after' ? 'closed' : status.state;
  return { ...status, ...closed, state, earlyClose: null };
}

// live | closed | stale, with the reason in plain words.
export function freshness(items, status, now, delayMinutes = 0) {
  const newest = newestQuote(items);
  const ageMin = (now - newest) / 60000;
  const newestYmd = etParts(new Date(newest)).ymd;
  if (status.state === 'open') {
    // A 15-minute-delayed feed is normally ~16 minutes old; stale means no update for 15 more.
    if (ageMin > staleLimit(delayMinutes)) return { level: 'stale', newest, ageMin, reason: 'Prices are not updating' };
    // One symbol stuck on an old print must not ride on the others' freshness.
    const oldest = oldestQuote(items);
    if ((now - oldest) / 60000 > STALE_SYMBOL_MINUTES) {
      const sym = items.find(q => Date.parse(q.provider_update_at_utc) === oldest)?.symbol || 'A holding';
      return { level: 'stale', newest, ageMin, reason: `${sym} has not updated since ${new Date(oldest).toISOString().slice(11, 16)} UTC` };
    }
    return { level: 'live', newest, ageMin };
  }
  if (newestYmd < status.lastClosedSession) {
    return { level: 'stale', newest, ageMin, reason: 'Prices are from an earlier session' };
  }
  // Same session, but saved well before that session's close: not closing prices.
  const { minutes } = etParts(new Date(newest));
  if (newestYmd === status.lastClosedSession && minutes < status.lastClosedAt - 20) {
    return { level: 'stale', newest, ageMin, reason: 'Last saved prices are from before the close' };
  }
  return { level: 'closed', newest, ageMin };
}

// ---------- portfolio math ----------
// Full payload: integer cents x whole shares, exact. Public payload: approximate (payload.approx,
// build.py public_view): weights and gains rounded once per holdings period, moved by live prices.

// The public payload's model: each holding's size in "share of the portfolio at the reference
// prices" units, so size x price adds up to 1 at those prices. Null for the full payload.
export function approxModel(payload) {
  const a = payload.amounts !== 'shown' && payload.approx;
  if (!a) return null;
  const ref = a.ref.prices;
  const wsum = payload.holdings.reduce((t, h) => t + Number(h.weight), 0);
  const size = new Map(payload.holdings.map(h => [h.symbol, Number(h.weight) / wsum / Number(ref[h.symbol])]));
  const avg = new Map(payload.holdings.map(h => [h.symbol, Number(ref[h.symbol]) / (1 + Number(h.gain_at_ref))]));
  return { a, ref, size, avg };
}

export function compute(payload) {
  const quotes = new Map(payload.quotes.items.map(q => [q.symbol, q]));
  const dollars = payload.amounts === 'shown';
  const model = approxModel(payload);
  if (model) return computeApprox(payload, quotes, model);
  const tradeSize = t => Number(dollars ? t.shares : t.shares_units);
  const rows = payload.holdings.map(h => {
    const q = quotes.get(h.symbol);
    const price = Number(q.price);
    const prev = Number(q.previous_close);
    const size = dollars ? Number(h.shares) : Number(h.units);
    // Whole 1/100 cents: an official close can have more than two decimals (SOFI 13.305 on Dec 23, 2026).
    const parts = p => Math.round(p * 10000);
    const notes = positionNotes(h, price);
    // Trades in this symbol during the quote's session: shares bought today start at their buy
    // price, and shares sold today count their move from yesterday's close up to the sale.
    const qt = Date.parse(q.provider_update_at_utc), qDay = etParts(new Date(qt)).ymd;
    const today = (payload.trades || []).filter(t => t.symbol === h.symbol && Date.parse(t.executed_at_utc) <= qt &&
      etParts(new Date(Date.parse(t.executed_at_utc))).ymd === qDay && Number.isFinite(tradeSize(t)));
    const bought = today.filter(t => t.type === 'buy'), sold = today.filter(t => t.type === 'sell');
    const sizeAtOpen = size - bought.reduce((a, t) => a + tradeSize(t), 0) + sold.reduce((a, t) => a + tradeSize(t), 0);
    const money = (p, n) => (dollars ? (parts(p) * n) / 10000 : p * n);
    const value = money(price, size);
    const openValue = money(prev, sizeAtOpen);
    const boughtValue = bought.reduce((a, t) => a + money(Number(t.price), tradeSize(t)), 0);
    const prevValue = openValue + boughtValue;
    const proceeds = sold.reduce((a, t) => a + money(Number(t.price), tradeSize(t)), 0);
    const dayValue = value + proceeds - prevValue;
    const cost = dollars ? Number(h.cost_basis) : Number(h.avg_cost) * size;
    return {
      ...h, price, prev, value, prevValue, openValue, boughtValue, proceeds, cost,
      // dayPct is the club's own day on this holding; stockDayPct is the stock's move (tape, SPY benchmark).
      dayChange: price - prev, stockDayPct: price / prev - 1,
      dayValue, dayPct: prevValue > 0 ? dayValue / prevValue : price / prev - 1,
      gainValue: value - cost,
      costPct: price / Number(h.avg_cost) - 1,
      asOf: qt,
      boughtToday: bought.length > 0, tradedToday: today.length > 0, ...notes,
    };
  });
  const sum = k => rows.reduce((a, r) => a + r[k], 0);
  const total = sum('value');
  // Without a saved base, a sale funding a purchase must not count as new money.
  let dayBase = sum('openValue') + Math.max(0, sum('boughtValue') - sum('proceeds'));
  let dayChange = sum('dayValue');
  // A complete sale leaves no row above. On trade days start with all of yesterday's
  // holdings and include every signed flow, just as the Days page does.
  if (dollars && payload.daily?.value && payload.flows?.length && payload.calendar) {
    const at = newestQuote(payload.quotes.items);
    const day = etParts(new Date(at)).ymd;
    const flows = payload.flows.filter(f => Date.parse(f.effective_utc) <= at && etParts(new Date(f.effective_utc)).ymd === day);
    const i = payload.daily.dates.lastIndexOf(previousSession(day, payload.calendar));
    if (flows.length && i >= 0 && Number(payload.daily.value[i]) > 0) {
      const base = Number(payload.daily.value[i]) + flows.reduce((net, f) => net + Number(f.amount), 0);
      if (base > 0) {
        dayBase = base;
        dayChange = total - base;
      }
    }
  }
  const cost = sum('cost');
  rows.forEach(r => { r.weight = r.value / total; });
  const spy = rows.find(r => r.symbol === 'SPY');
  return {
    rows, dollars, total, cost,
    dayChange, dayPct: dayChange / dayBase, dayBase,
    gain: total - cost, gainPct: total / cost - 1,
    spyDayPct: spy ? spy.stockDayPct : null,
  };
}

// Public payload: the same summary from the rounded weights. No trade sizes are known, so a holding's
// day is the stock's move, and a position bought today counts from yesterday's close.
function computeApprox(payload, quotes, model) {
  const rows = payload.holdings.map(h => {
    const q = quotes.get(h.symbol);
    const price = Number(q.price), prev = Number(q.previous_close);
    const size = model.size.get(h.symbol), avg = model.avg.get(h.symbol);
    const value = size * price, openValue = size * prev, cost = size * avg;
    return {
      ...h, avg_cost: avg, price, prev, value, prevValue: openValue, openValue, boughtValue: 0, proceeds: 0, cost,
      dayChange: price - prev, stockDayPct: price / prev - 1, dayValue: value - openValue, dayPct: price / prev - 1,
      gainValue: value - cost, costPct: price / avg - 1, asOf: Date.parse(q.provider_update_at_utc),
      boughtToday: false, tradedToday: false, ...positionNotes(h, price),
    };
  });
  const sum = k => rows.reduce((a, r) => a + r[k], 0);
  const total = sum('value'), cost = sum('cost'), dayBase = sum('openValue');
  rows.forEach(r => { r.weight = r.value / total; });
  const spy = rows.find(r => r.symbol === 'SPY');
  return {
    rows, dollars: false, approx: true, total, cost,
    dayChange: sum('dayValue'), dayPct: sum('dayValue') / dayBase, dayBase,
    gain: total - cost, gainPct: total / cost - 1,
    spyDayPct: spy ? spy.stockDayPct : null,
  };
}

// Formatters that say a figure is approximate (public payload): "≈5%" for a weight, "≈+12%" for a
// holding's gain (rounded to 1%), "≈−3.2%" for a portfolio figure. Exact figures keep the usual ones.
export const fmtWeightFor = s => (s.approx ? x => `≈${Math.round(x * 100)}%` : fmtWeight);
export const fmtPctFor = (s, digits = 2) => (s.approx ? x => `≈${fmtPct(x, Math.min(digits, 1))}` : x => fmtPct(x, digits));
export const fmtHoldingPctFor = s => (s.approx ? x => `≈${fmtPct(x, 0)}` : x => fmtPct(x, 1));
export const fmtAvgCostFor = s => (s.approx ? x => `≈$${Number(x.toPrecision(3)).toLocaleString('en-US')}` : x => `$${fmtPrice(x)}`);

// New positions and stop-loss rules recorded with a buy (build.py: holdings[].opened / .stop).
// sinceBuy: price vs the first buy price. stopGap: how far the price is above the stop, as a
// share of the price (0.12 = the stop is 12% below). stopLevel: ok | near (within 5%) | hit.
export const STOP_NEAR = 0.05;
export function positionNotes(h, price) {
  const out = {};
  if (h.opened) {
    out.openedAt = Date.parse(h.opened.executed_at_utc);
    out.buyPrice = Number(h.opened.price);
    out.sinceBuy = price / out.buyPrice - 1;
  }
  if (h.stop && Number(h.stop.price) > 0) {
    out.stopPrice = Number(h.stop.price);
    out.stopRule = h.stop.rule || null;
    out.stopGap = 1 - out.stopPrice / price;
    out.stopLevel = price <= out.stopPrice ? 'hit' : out.stopGap <= STOP_NEAR ? 'near' : 'ok';
  }
  return out;
}

// Positions bought within `days` of `now` (default two weeks): shown as NEW on the screens.
export const isNew = (r, now, days = 14) => r.openedAt !== undefined && now - r.openedAt < days * 86400000 && now >= r.openedAt;

// Time-weighted return since the Sept 22 statement. build.py chains it over the saved points
// (history[].twr); the live link uses the trades recorded after the last saved point, so money
// added for a purchase never shows up as gain.
export function sinceStatement(payload, summary) {
  const model = summary.approx && approxModel(payload);
  if (model) return (1 + Number(model.a.twr)) * summary.total - 1;     // total is 1 at the reference prices
  const hist = payload.history;
  const last = hist[hist.length - 1];
  const dollars = summary.dollars;
  const valueOf = h => (dollars ? Number(h.value) : (Number(h.index) / 100) * Number(payload.statement.units_value));
  if (!last || last.twr === undefined) {
    // Older payloads: no trades recorded, so value over statement value is the same thing.
    return dollars ? summary.total / Number(payload.statement.value) - 1 : summary.total / Number(payload.statement.units_value) - 1;
  }
  const lastT = Date.parse(last.as_of_utc);
  const newest = newestQuote(payload.quotes.items);
  const flowAfter = (payload.flows || [])
    .filter(f => Date.parse(f.effective_utc) > lastT && Date.parse(f.effective_utc) <= newest)
    .reduce((a, f) => a + Number(dollars ? f.amount : f.amount_units), 0);
  return (1 + Number(last.twr)) * summary.total / (valueOf(last) + flowAfter) - 1;
}

// The S&P 500 over the same period as sinceStatement: SPY's price now over its price at the Sept 22
// statement (history[0].spy). Price return only: SPY's dividends are not in the saved quotes.
export function spySinceStatement(payload) {
  const start = Number(payload.history?.[0]?.spy);
  const q = payload.quotes.items.find(x => x.symbol === 'SPY');
  return start > 0 && q && Number(q.price) > 0 ? Number(q.price) / start - 1 : null;
}

// The percent-only payload has per-share dividends but no club total return.
// Compare both lines on the same basis.
export const withDivs = b => b.history.at(-1)?.twr_total !== undefined;

// Return since Sept 22 with dividends (history[].twr_total), carried to the newest quote.
export function sinceTotal(b, S) {
  const last = b.history.at(-1);
  const price = sinceStatement(b, S);
  return !withDivs(b) ? price : (1 + Number(last.twr_total)) / (1 + Number(last.twr)) * (1 + price) - 1;
}

// SPY since the statement price, plus its dividends per share over the statement price.
export function spyTotal(b) {
  const p = spySinceStatement(b);
  if (p === null || !withDivs(b)) return p;
  return p + (b.dividends || []).filter(d => d.symbol === 'SPY').reduce((a, d) => a + Number(d.per_share), 0) / Number(b.history[0].spy);
}

// "If $100 had followed us": the club's time-weighted return and SPY's price return over the same
// period, as dollars per $100. Works in whole cents so the two values and the gap always agree.
// Null when either return is unknown. The scale always holds both values: $100 plus and minus a
// round step, never below $0, so past a 100% move it is no longer centred (midPos says where $100 is).
export function hundredStory(club, spy) {
  if (club === null || spy === null || !Number.isFinite(club) || !Number.isFinite(spy)) return null;
  const clubC = Math.round(10000 * (1 + club)), spyC = Math.round(10000 * (1 + spy));
  const gapC = clubC - spyC;
  const far = Math.max(Math.abs(clubC - 10000), Math.abs(spyC - 10000)) / 100;
  const R = [5, 10, 20, 50, 100, 200, 500, 1000].find(r => far * 1.25 <= r) || Math.ceil(far * 1.25 / 1000) * 1000;
  const lo = Math.max(0, 100 - R), hi = 100 + R;
  const pos = c => (c / 100 - lo) / (hi - lo);
  return { clubC, spyC, gapC, verdict: gapC > 0 ? 'ahead' : gapC < 0 ? 'behind' : 'level',
    lo, hi, midPos: pos(10000), clubPos: pos(clubC), spyPos: pos(spyC) };
}

// Recent headlines (web/data/news.json, written by tools/snapshot_news.py): which ones to show.
// Titles are shown exactly as Yahoo Finance's feed gave them; only complete https rows for symbols we hold and
// inside the last `days` days pass. Newest first, at most `perSymbol` per holding and `max` in all.
// Returns null when the file is unusable or its last check is older than `staleHours`, so a page can say
// "unavailable" and never show old headlines as if they were current.
export function selectNews(doc, nowMs, { held = null, days = 7, perSymbol = 2, max = 10, staleHours = 72 } = {}) {
  const checked = Date.parse(doc?.checked_at_utc);
  if (!doc || !Array.isArray(doc.items) || !Number.isFinite(checked) || nowMs - checked > staleHours * 3600e3) return null;
  const seen = new Set(), count = new Map(), items = [];
  const ok = i => {
    const t = Date.parse(i?.published_utc);
    return i && typeof i.symbol === 'string' && typeof i.title === 'string' && i.title.trim() && /^https:\/\//.test(i.link || '')
      && Number.isFinite(t) && t >= nowMs - days * 86400e3 && t <= nowMs + 3600e3 && (!held || held.has(i.symbol));
  };
  for (const i of doc.items.filter(ok).sort((a, b) => Date.parse(b.published_utc) - Date.parse(a.published_utc))) {
    const titleKey = i.title.replace(/\s+/g, ' ').toLowerCase();
    if (seen.has(i.link) || seen.has(titleKey) || (count.get(i.symbol) || 0) >= perSymbol) continue;
    seen.add(i.link); seen.add(titleKey); count.set(i.symbol, (count.get(i.symbol) || 0) + 1);
    items.push(i);
    if (items.length >= max) break;
  }
  return { items, checked, failed: Array.isArray(doc.symbols_failed) ? doc.symbols_failed.length : 0 };
}

// Buy/sell tips and listicles stay off the TV's news slide: the club reports headlines, it makes no calls.
// Mirrors "exclude" in data/source/market-topics.json, which snapshot_market_news.py applies to the market feeds.
export const TIP_TITLE = /(?<![A-Za-z0-9])((stocks?|shares|ETFs?|funds?) to (buy|sell|own|watch)|buy now|should you (buy|sell)|is it time to (buy|sell)|(buy|sell) (the dip|rating)|top picks?|best (stocks?|ETFs?)|prediction:)(?![A-Za-z0-9])/i;

// The TV's news slide (tv.html renderNews): headlines about the holdings (news.json, `held` = current holdings from the build) and
// market-wide risk headlines (market-news.json, tools/snapshot_market_news.py), newest first, one row per link
// and per title. Each file is checked on its own: a missing, broken or stale file (last check older than
// `staleHours`) adds nothing, and null means nothing to show, so the TV leaves the slide out.
// `sources` (a Set of source names, or null for all) keeps only those sources: the TV passes
// Set(['Federal Reserve']) until the club decides open row O5 (Yahoo headlines on the public TV).
export function tickerNews(holdingsDoc, marketDoc, nowMs, { held = null, days = 4, perSymbol = 1, maxHoldings = 12, perTopic = 2, maxMarket = 10, staleHours = 72, sources = null } = {}) {
  const allowed = src => !sources || sources.has(src);
  const fresh = d => { const c = Date.parse(d?.checked_at_utc); return d && Array.isArray(d.items) && Number.isFinite(c) && nowMs - c <= staleHours * 3600e3; };
  // Tips are removed before the per-holding cap, so a tip never takes a holding's only place.
  const noTips = d => (d && Array.isArray(d.items) ? { ...d, items: d.items.filter(i => !TIP_TITLE.test(String(i?.title ?? ''))) } : d);
  const h = holdingsDoc && allowed('Yahoo Finance') ? selectNews(noTips(holdingsDoc), nowMs, { held, days, perSymbol, max: maxHoldings, staleHours }) : null;
  const holdings = (h?.items || [])
    .map(i => ({ kind: 'holding', tag: i.symbol.replace('/', '.'), title: i.title.trim(), link: i.link, published_utc: i.published_utc, source: 'Yahoo Finance' }));
  const market = [];
  if (fresh(marketDoc)) {
    const count = new Map();
    const ok = i => {
      const t = Date.parse(i?.published_utc);
      return i && typeof i.topic === 'string' && typeof i.label === 'string' && typeof i.title === 'string' && i.title.trim()
        && /^https:\/\//.test(i.link || '') && Number.isFinite(t) && t >= nowMs - days * 86400e3 && t <= nowMs + 3600e3
        && allowed(i.source || 'Yahoo Finance')
        && !TIP_TITLE.test(i.title);   // the snapshot script drops tips too; this keeps an older or hand-made file honest
    };
    // The Fed's own releases take their places first, so newer news stories never push them past `maxMarket`.
    const official = i => (i.source === 'Federal Reserve' ? 0 : 1);
    for (const i of marketDoc.items.filter(ok).sort((a, b) => official(a) - official(b) || Date.parse(b.published_utc) - Date.parse(a.published_utc))) {
      const k = `${i.topic}|${i.source}`;   // per topic and source, so news stories never crowd out the Fed's own release
      if ((count.get(k) || 0) >= perTopic || market.length >= maxMarket) continue;
      count.set(k, (count.get(k) || 0) + 1);
      market.push({ kind: 'market', tag: i.label, title: i.title.trim(), link: i.link, published_utc: i.published_utc, source: i.source || 'Yahoo Finance' });
    }
  }
  const seen = new Set(), items = [];
  for (const i of [...market, ...holdings].sort((a, b) => Date.parse(b.published_utc) - Date.parse(a.published_utc))) {
    const key = i.title.replace(/\s+/g, ' ').toLowerCase();
    if (seen.has(i.link) || seen.has(key)) continue;
    seen.add(i.link); seen.add(key);
    items.push(i);
  }
  if (!items.length) return null;
  return { items, sources: [...new Set(items.map(i => i.source))] };
}

// How the cost basis moved since the Sept 22 statement (full payload only):
// start + bought - cost of shares sold = now. A sale removes only the sold shares' original cost,
// while the buy spends the whole proceeds, so a gain that is reinvested raises the basis.
export function costBasisWalk(payload) {
  if (payload.amounts !== 'shown' || !payload.statement?.basis) return null;
  const trades = payload.trades || [];
  const sum = (f, k) => trades.filter(f).reduce((a, t) => a + Number(t[k] || 0), 0);
  const start = Number(payload.statement.basis);
  const bought = sum(t => t.type === 'buy', 'amount');
  const removed = sum(t => t.type === 'sell', 'cost_removed');
  const proceeds = sum(t => t.type === 'sell', 'amount');
  const realized = sum(t => t.type === 'sell', 'realized_gain');
  return { start, bought, removed, proceeds, realized, end: start + bought - removed, change: bought - removed, cashKept: proceeds - bought };
}

// The walk in sentences. Every branch must stay true for any mix of buys and sales: a gain or a
// loss, proceeds reinvested in full, in part or not at all, and buys paid for with other money.
export function costBasisStory(w, estimated = false, boughtEstimated = false) {
  const usd = v => fmtUsd(Math.abs(v), true), zero = v => Math.abs(v) < 0.005;
  const est = estimated ? ' (estimated)' : '', bEst = boughtEstimated ? ' (estimated)' : '';
  const out = [];
  const sold = !zero(w.removed) || !zero(w.proceeds);
  if (sold) {
    const result = zero(w.realized) ? `so there is no realized gain or loss${est}`
      : `so the realized ${w.realized > 0 ? 'gain' : 'loss'} is ${usd(w.realized)}${est}`;
    const perSale = zero(w.proceeds - w.removed - w.realized) ? '' : ' (each sale is rounded to the cent)';
    out.push(`A sale removes only the original cost of the shares sold (${usd(w.removed)}). The sales brought in ${usd(w.proceeds)}${est}, ${result}${perSale}.`);
  }
  const moved = zero(w.change) ? 'did not change' : `${w.change > 0 ? 'rose' : 'fell'} by ${usd(w.change)}`;
  if (!sold) {
    out.push(`The club bought ${usd(w.bought)}${bEst} of shares and sold nothing, so the cost basis ${moved}.`);
  } else if (zero(w.bought)) {
    out.push(`Nothing was bought, so the cost basis ${moved}: the original cost of the shares sold.`);
  } else {
    let s = `The club bought ${usd(w.bought)}${bEst} of shares. Bought minus the original cost of the shares sold: the cost basis ${moved}.`;
    if (zero(w.cashKept)) s += ' All of the sale proceeds were reinvested.';
    else if (w.cashKept > 0) s += ` ${usd(w.cashKept)} of the sale proceeds was not reinvested; the club records no cash balance.`;
    else s += ` The purchases cost ${usd(w.cashKept)} more than the sales brought in; that money did not come from these sales.`;
    out.push(s);
    if (w.realized >= 0.005 && w.change >= 0.005 && w.cashKept >= -0.005 && zero(w.realized - w.cashKept - w.change)) {
      out.push(zero(w.cashKept) ? 'The rise is the realized gain, reinvested. It is not money added by members.'
        : `The rise is the realized gain that was reinvested: ${usd(w.realized)} minus the ${usd(w.cashKept)} not reinvested. It is not money added by members.`);
    }
  }
  return out;
}

// Gain including sales: unrealized gain on what we hold plus gain realized by sales up to the
// newest quote. The percent is over the net money put in (see below).
export function totalGain(payload, summary) {
  const model = summary.approx && approxModel(payload);
  if (model) {
    // Over the net money put in, from the rounded gain at the reference prices. Realized gain is in it.
    const pct = (1 + Number(model.a.gain)) * summary.total - 1;
    const share = model.a.realized_share;
    return { gain: pct, pct, realized: null, soldCost: null, realizedShare: share === null || share === undefined ? null : Number(share),
      estimated: (payload.trades || []).some(t => t.type === 'sell' && t.estimated) };
  }
  const newest = newestQuote(payload.quotes.items), d = summary.dollars;
  const sold = (payload.realized || []).filter(r => Date.parse(r.executed_at_utc) <= newest);
  const realized = sold.reduce((a, r) => a + Number(d ? r.gain : r.gain_units), 0);
  const soldCost = sold.reduce((a, r) => a + Number(d ? r.cost : r.cost_units), 0);
  const gain = summary.gain + realized;
  // Over the net money put in (statement cost plus outside flows) = current cost - realized gain,
  // so selling one holding to buy another does not change the percent.
  return { gain, pct: gain / (summary.cost - realized), realized, soldCost, estimated: sold.some(r => r.estimated) };
}

// History as {t, y} points: dollars when shown, otherwise an index (statement = 100).
// A live point is appended when quotes are newer than the last saved observation.
export function historySeries(payload, summary) {
  // Public payload: the time-weighted return as an index (statement = 100); it has no value series.
  const pts = payload.history.map(h => ({
    t: Date.parse(h.as_of_utc),
    y: summary.dollars ? Number(h.value) : 100 * (1 + Number(h.twr)),
    kind: h.kind,
  }));
  const newest = newestQuote(payload.quotes.items);
  const last = pts[pts.length - 1];
  if (!last || newest > last.t + 60000) {
    const y = summary.dollars ? summary.total : 100 * (1 + sinceStatement(payload, summary));
    pts.push({ t: newest, y, kind: 'live' });
  }
  return pts;
}

// ---------- formatting ----------

const usd0 = new Intl.NumberFormat('en-US', { style: 'currency', currency: 'USD', maximumFractionDigits: 0 });
const usd2 = new Intl.NumberFormat('en-US', { style: 'currency', currency: 'USD', minimumFractionDigits: 2, maximumFractionDigits: 2 });
// A figure the payload does not carry (null, undefined, NaN, Infinity) prints as a dash, never as
// "NaN", "−NaN%" or a confident "+0.00%" (null >= 0 is true). MISSING is the dash every page uses.
export const MISSING = '—';
const num = x => (x === null || x === undefined || x === '' ? NaN : Number(x));
const ok = x => Number.isFinite(num(x));
export const fmtUsd = (x, cents = false) => (ok(x) ? (cents ? usd2 : usd0).format(num(x)) : MISSING);
export const fmtSignedUsd = (x, cents = false) => (ok(x) ? `${num(x) >= 0 ? '+' : '−'}${(cents ? usd2 : usd0).format(Math.abs(num(x)))}` : MISSING);
export const fmtPct = (x, digits = 2) => (ok(x) ? `${num(x) >= 0 ? '+' : '−'}${Math.abs(num(x) * 100).toFixed(digits)}%` : MISSING);
export const fmtWeight = x => (ok(x) ? `${(num(x) * 100).toFixed(1)}%` : MISSING);
export const fmtPrice = x => (ok(x) ? num(x).toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 }) : MISSING);
// "$12.35", or the dash when there is no price (so a page never prints "$NaN" or "$—").
export const fmtDollarPrice = x => (ok(x) ? `$${fmtPrice(x)}` : MISSING);
// A dividend per share as the tables print it: 3 decimals under $1 ("$0.169"), else 2.
export const fmtPerShare = x => (ok(x) && num(x) > 0 ? `$${num(x).toFixed(num(x) < 1 ? 3 : 2)}` : MISSING);
export const arrow = x => (x > 0 ? '▲' : x < 0 ? '▼' : '■');
export const dir = x => (x > 0 ? 'up' : x < 0 ? 'down' : 'flat');

// A date that is not on record prints as the dash instead of throwing (Intl throws RangeError on NaN,
// which blanked whole sections: report.html, risk.html).
const okT = t => Number.isFinite(t instanceof Date ? t.getTime() : t);
export const fmtTime = t => (okT(t) ? new Intl.DateTimeFormat('en-US', { timeZone: ET, hour: 'numeric', minute: '2-digit' }).format(t) + ' ET' : MISSING);
export const fmtDay = t => (okT(t) ? new Intl.DateTimeFormat('en-US', { timeZone: ET, weekday: 'short', month: 'short', day: 'numeric' }).format(t) : MISSING);
export const fmtShortDate = t => (okT(t) ? new Intl.DateTimeFormat('en-US', { timeZone: ET, month: 'short', day: 'numeric' }).format(t) : MISSING);
// "3 hours ago", "yesterday", "Nov 9": how long since a headline, in words.
export function ago(thenMs, nowMs) {
  const m = Math.max(0, Math.round((nowMs - thenMs) / 60000));
  if (m < 2) return 'just now';
  if (m < 60) return `${m} minutes ago`;
  const h = Math.round(m / 60);
  if (h < 24) return h === 1 ? '1 hour ago' : `${h} hours ago`;
  const d = Math.floor(m / 1440);
  return d === 1 ? 'yesterday' : `${d} days ago`;
}
// "5m", "3h", "2d": a headline's age on the TV's news slide, short enough to read across the cafe.
export function agoShort(thenMs, nowMs) {
  const m = Math.max(0, Math.floor((nowMs - thenMs) / 60000));
  if (m < 60) return `${Math.max(1, m)}m`;
  if (m < 1440) return `${Math.floor(m / 60)}h`;
  return `${Math.floor(m / 1440)}d`;
}
export const fmtYmd = ymd => fmtDay(new Date(`${ymd}T16:00:00Z`));

export const STATUS_LABEL = { open: 'Market open', pre: 'Pre-market', after: 'After hours', closed: 'Market closed' };

export function el(tag, attrs = {}, ...kids) {
  const n = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (k === 'class') { if (v) n.className = v; }
    else if (k === 'style') n.style.cssText = v;
    else if (v !== null && v !== undefined && v !== false) n.setAttribute(k, v);
  }
  for (const kid of kids.flat()) if (kid !== null && kid !== undefined && kid !== false) n.append(kid);
  return n;
}

// Pick which x-axis date labels to draw so none overlap. Each label's box depends on its anchor
// (first: start, last: end, others: middle). The newest and the first are always kept.
export function pickDateLabels(xs, texts, charPx, padPx) {
  const n = xs.length, box = i => {
    const w = texts[i].length * charPx;
    return i === 0 ? [xs[i], xs[i] + w] : i === n - 1 ? [xs[i] - w, xs[i]] : [xs[i] - w / 2, xs[i] + w / 2];
  };
  const kept = [];
  const fits = i => kept.every(j => { const a = box(i), b = box(j); return a[1] + padPx <= b[0] || b[1] + padPx <= a[0]; });
  for (const i of [n - 1, 0, ...Array.from({ length: Math.max(0, n - 2) }, (_, k) => n - 2 - k)]) {
    if (i < 0 || kept.includes(i)) continue;
    if (i === n - 1 || fits(i)) kept.push(i);
  }
  return new Set(kept);
}

// SVG line chart of discrete saved observations. Returns an <svg> element.
export function lineChart(points, { width, height, pad = 40, left: leftPad, unit = 1, format, dollars }) {
  const NS = 'http://www.w3.org/2000/svg';
  const svg = document.createElementNS(NS, 'svg');
  svg.setAttribute('viewBox', `0 0 ${width} ${height}`);
  svg.setAttribute('role', 'img');
  const ys = points.map(p => p.y).filter(Number.isFinite);
  if (ys.length < 2) return svg;
  const t0 = points[0].t, t1 = points[points.length - 1].t;
  let lo = Math.min(...ys), hi = Math.max(...ys);
  const span = hi - lo || hi * 0.01;
  lo -= span * 0.25; hi += span * 0.25;
  const left = leftPad ?? pad * 2.6, right = pad * 0.6, top = pad * 0.5, bottom = pad * 1.1;
  const x = t => left + ((t - t0) / (t1 - t0 || 1)) * (width - left - right);
  const y = v => top + (1 - (v - lo) / (hi - lo)) * (height - top - bottom);
  const add = (tag, attrs) => {
    const n = document.createElementNS(NS, tag);
    for (const [k, v] of Object.entries(attrs)) n.setAttribute(k, v);
    svg.append(n);
    return n;
  };
  for (let i = 0; i <= 3; i++) {
    const v = lo + ((hi - lo) * i) / 3;
    add('line', { x1: left, x2: width - right, y1: y(v), y2: y(v), class: 'grid' });
    add('text', { x: left - 10 * unit, y: y(v) + 6 * unit, class: 'axis', 'text-anchor': 'end' }).textContent = format(v);
  }
  const valid = points.filter(p => Number.isFinite(p.y));
  add('polyline', { points: valid.map(p => `${x(p.t)},${y(p.y)}`).join(' '), class: 'line' });
  valid.forEach((p, i) => {
    add('circle', { cx: x(p.t), cy: y(p.y), r: (i === valid.length - 1 ? 7 : 5) * unit, class: `dot ${p.kind}` });
  });
  // Date labels that do not overlap (newest and first kept).
  const labelIdx = pickDateLabels(valid.map(p => x(p.t)), valid.map(p => fmtShortDate(p.t)), 9 * unit, 14 * unit);
  valid.forEach((p, i) => {
    if (!labelIdx.has(i)) return;
    add('text', { x: x(p.t), y: height - bottom * 0.25, class: 'axis', 'text-anchor': i === 0 ? 'start' : i === valid.length - 1 ? 'end' : 'middle' })
      .textContent = fmtShortDate(p.t);
  });
  svg.setAttribute('aria-label', `Portfolio ${dollars ? 'value' : 'index'} at ${valid.length} saved observations`);
  return svg;
}

// ---------- portfolio vs market ----------
// Gain over cost basis at each saved observation, for: the whole portfolio, the club's own
// SPY position (the IPS benchmark), and the stock picks without SPY. Each point uses the cost
// and SPY position held at that moment (build.py), so a new buy does not move earlier points.
// Statement purchase dates are unknown, so this is unrealized gain on what was paid, not a
// same-period benchmark return. The public payload has its own (comparisonApprox).
export function comparisonSeries(payload, summary) {
  const spyH = payload.holdings.find(h => h.symbol === 'SPY');
  const tg = totalGain(payload, summary);
  if (summary.approx) return comparisonApprox(payload, summary, tg, spyH);
  if (!spyH) {
    // No SPY position (sold out): only the portfolio line.
    const pts = payload.history.map(h => ({ t: Date.parse(h.as_of_utc), y: (Number(summary.dollars ? h.value : (Number(h.index) / 100) * Number(payload.statement.units_value))
      - Number(summary.dollars ? h.cost : h.cost_units) + Number(summary.dollars ? h.realized : h.realized_units)) /
      (Number(summary.dollars ? h.cost : h.cost_units) - Number(summary.dollars ? h.realized : h.realized_units)) }));
    pts.push({ t: newestQuote(payload.quotes.items), live: true, y: tg.pct });
    return [{ name: 'Portfolio', cls: 'port', points: pts }];
  }
  const now = {
    cost: summary.cost, realized: tg.realized, soldCost: tg.soldCost,
    spySize: summary.dollars ? Number(spyH.shares) : Number(spyH.units),
    spyAvg: Number(spyH.avg_cost),
  };
  const d = summary.dollars;
  const valueAt = h => (d ? Number(h.value) : (Number(h.index) / 100) * Number(payload.statement.units_value));
  const pts = payload.history.map(h => {
    const cost = Number(d ? h.cost : h.cost_units), spySize = Number(d ? h.spy_shares : h.spy_units);
    const spyCost = Number(d ? h.spy_cost : h.spy_cost_units);
    const known = Number.isFinite(cost) && cost > 0 && spySize > 0 && spyCost > 0;
    return { t: Date.parse(h.as_of_utc), spy: Number(h.spy), total: valueAt(h),
      ...(known ? { cost, spySize, spyAvg: spyCost / spySize,
        realized: Number(d ? h.realized : h.realized_units) || 0, soldCost: Number(d ? h.sold_cost : h.sold_cost_units) || 0 } : now) };
  });
  const newest = newestQuote(payload.quotes.items);
  if (!pts.length || newest > pts[pts.length - 1].t + 60000) {
    pts.push({ t: newest, live: true, total: summary.total, ...now,
      spy: Number(payload.quotes.items.find(q => q.symbol === 'SPY').price) });
  }
  return [
    // Portfolio: unrealized plus realized gain, over the net money put in (so a reallocation is flat).
    { name: 'Portfolio', cls: 'port', points: pts.map(p => ({ t: p.t, live: p.live, y: (p.total - p.cost + p.realized) / (p.cost - p.realized) })) },
    { name: 'SPY position', cls: 'spy', points: pts.map(p => ({ t: p.t, live: p.live, y: p.spy / p.spyAvg - 1 })) },
    { name: 'Stock picks', cls: 'picks',
      points: pts.map(p => ({ t: p.t, live: p.live, y: (p.total - p.spy * p.spySize) / (p.cost - p.spySize * p.spyAvg) - 1 })) },
  ];
}

// Public payload: build.py saved each point's model gains (gain, spy_gain, picks_gain); the live point
// moves the rounded figures at the reference prices by today's prices.
function comparisonApprox(payload, summary, tg, spyH) {
  const model = approxModel(payload);
  const newest = newestQuote(payload.quotes.items);
  const hist = payload.history;
  const live = !hist.length || newest > Date.parse(hist[hist.length - 1].as_of_utc) + 60000;
  const line = (name, cls, key, now) => ({ name, cls, points: [
    ...hist.filter(h => h[key] !== undefined).map(h => ({ t: Date.parse(h.as_of_utc), y: Number(h[key]) })),
    ...(live ? [{ t: newest, live: true, y: now }] : []) ] });
  const port = line('Portfolio', 'port', 'gain', tg.pct);
  if (!spyH || model.a.picks_gain === null) return [port];
  const picks = summary.rows.filter(r => r.symbol !== 'SPY');
  const pv = picks.reduce((a, r) => a + r.value, 0);
  const p0 = picks.reduce((a, r) => a + model.size.get(r.symbol) * Number(model.ref[r.symbol]), 0);
  const spyRow = summary.rows.find(r => r.symbol === 'SPY');
  return [port, line('SPY position', 'spy', 'spy_gain', spyRow.costPct),
    line('Stock picks', 'picks', 'picks_gain', (1 + Number(model.a.picks_gain)) * pv / p0 - 1)];
}

// Same-period comparison since the Sept 22 statement, both lines from 0%:
// Club = history[].twr (time-weighted, so a trade's money is not gain or loss) plus a live point
// from sinceStatement; S&P 500 = SPY's price over its statement price (dividends not counted).
export function sinceSeries(payload, summary) {
  const hist = payload.history || [];
  const spy0 = Number(hist[0]?.spy);
  const newest = newestQuote(payload.quotes.items);
  const last = hist[hist.length - 1];
  const live = !last || newest > Date.parse(last.as_of_utc) + 60000;
  // Older payloads have no twr: those points are skipped rather than drawn as NaN.
  const club = hist.map(h => ({ t: Date.parse(h.as_of_utc), y: Number(h.twr) })).filter(p => Number.isFinite(p.y));
  const spy = spy0 > 0 ? hist.filter(h => Number(h.spy) > 0).map(h => ({ t: Date.parse(h.as_of_utc), y: Number(h.spy) / spy0 - 1 })) : [];
  if (live && hist.length) {
    club.push({ t: newest, live: true, y: sinceStatement(payload, summary) });
    const ss = spySinceStatement(payload);
    if (ss !== null && spy.length) spy.push({ t: newest, live: true, y: ss });
  }
  if (!hist.length) club.push({ t: newest, live: true, y: 0 });   // no history yet: start the line at 0%
  return [{ name: 'Club', cls: 'port', points: club }, ...(spy.length ? [{ name: 'S&P 500', cls: 'spy', points: spy }] : [])];
}

// Multi-line % change chart with a zero line and end labels. Returns an <svg>.
export function compareChart(seriesIn, { width, height, pad = 18, left = 62, right = 200, unit = 1, charPx = 8 * unit, labelGap = 16 * unit,
  ariaNote = 'unrealized gain over cost since the Sept 22 statement; purchase dates unknown, so not a same-period return' }) {
  const series = seriesIn.filter(s => s.points && s.points.length);
  const NS = 'http://www.w3.org/2000/svg';
  const svg = document.createElementNS(NS, 'svg');
  svg.setAttribute('viewBox', `0 0 ${width} ${height}`);
  svg.setAttribute('role', 'img');
  const add = (tag, attrs, text) => {
    const n = document.createElementNS(NS, tag);
    for (const [k, v] of Object.entries(attrs)) n.setAttribute(k, v);
    if (text !== undefined) n.textContent = text;
    svg.append(n);
    return n;
  };
  const all = series.flatMap(s => s.points);
  const t0 = Math.min(...all.map(p => p.t)), t1 = Math.max(...all.map(p => p.t));
  let lo = Math.min(0, ...all.map(p => p.y)), hi = Math.max(0, ...all.map(p => p.y));
  const span = hi - lo || 0.01;
  lo -= span * 0.15; hi += span * 0.15;
  const top = pad * 0.6, bottom = pad * 1.6;
  const x = t => left + ((t - t0) / (t1 - t0 || 1)) * (width - left - right);
  const y = v => top + (1 - (v - lo) / (hi - lo)) * (height - top - bottom);
  const step = [0.0025, 0.005, 0.01, 0.02, 0.05, 0.1].find(s => (hi - lo) / s <= 7) || 0.2;
  for (let v = Math.ceil(lo / step) * step; v <= hi; v += step) {
    add('line', { x1: left, x2: width - right, y1: y(v), y2: y(v), class: Math.abs(v) < 1e-9 ? 'zero' : 'grid' });
    add('text', { x: left - 8 * unit, y: y(v) + 4 * unit, class: 'axis', 'text-anchor': 'end' }, Math.abs(v) < 1e-9 ? '0%' : `${v > 0 ? '+' : ''}${(v * 100).toFixed(1)}%`);
  }
  // date labels that do not overlap (newest and first kept)
  if (!series.length) return svg;    // nothing measurable to draw
  const pts0 = series[0].points;
  const keep = pickDateLabels(pts0.map(p => x(p.t)), pts0.map(p => fmtShortDate(p.t)), charPx, 12 * unit);
  pts0.forEach((p, i) => keep.has(i) && add('text', { x: x(p.t), y: height - bottom * 0.3, class: 'axis',
    'text-anchor': i === 0 ? 'start' : i === pts0.length - 1 ? 'end' : 'middle' }, fmtShortDate(p.t)));
  // lines, dots, end labels (nudged apart so they don't overlap)
  const ends = series.map(s => ({ s, last: s.points[s.points.length - 1] })).sort((a, b) => y(a.last.y) - y(b.last.y));
  let prevY = -Infinity;
  for (const { s, last } of ends) {
    add('polyline', { points: s.points.map(p => `${x(p.t)},${y(p.y)}`).join(' '), class: `line ${s.cls}` });
    s.points.forEach(p => add('circle', { cx: x(p.t), cy: y(p.y), r: (p.live ? 5 : 3.5) * unit, class: `dot ${s.cls}` }));
    const ly = Math.max(y(last.y) + 4 * unit, prevY + labelGap);
    prevY = ly;
    add('text', { x: x(last.t) + 10 * unit, y: ly, class: `endlabel ${s.cls}` }, `${s.name} ${fmtPct(last.y, 1)}`);
  }
  svg.setAttribute('aria-label', series.map(s => `${s.name} ${fmtPct(s.points[s.points.length - 1].y, 1)}`).join(', ') + ' ' + ariaNote);
  return svg;
}

// ---------- spike additions: alarm level, names, trade-day stories, swaps, dividends, projections ----------

// How loud the price-age notice should be. Only prices that stop updating while the market is open
// are an alarm; everything else is a quiet note beside the "Saved prices" notice:
// { tone: 'ok' | 'note' | 'alarm', text }. An exchange calendar that ran out is not an alarm: see
// seenStatus.
export function priceNotice(fr, status) {
  if (fr.level === 'stale' && status.state === 'open') return { tone: 'alarm', text: `${fr.reason}. Numbers are from ${fmtTime(fr.newest)}, not now.` };
  if (fr.level === 'stale') return { tone: 'note', text: `Prices as of ${fmtTime(fr.newest)}, ${fmtShortDate(fr.newest)}` + (fr.reason === 'Last saved prices are from before the close' ? ' (before the close)' : '') };
  if (fr.level === 'closed') return { tone: 'ok', text: `Closing prices, ${fmtShortDate(fr.newest)}` };
  return { tone: 'ok', text: `Prices as of ${fmtTime(fr.newest)}` };
}

// "Alphabet Class A" -> "Alphabet"; SPY -> "our S&P 500 fund". Names only, for sentences.
export function shortName(sym, name) {
  if (sym === 'SPY') return 'our S&P 500 fund';
  return String(name || sym).replace(/\s+Class [A-C]$/i, '').replace(/,?\s+(Inc\.?|Corporation|Corp\.?|Platforms|Technologies|Technology|Holdings)$/i, '').trim();
}
export const joinNames = xs => (xs.length <= 1 ? xs.join('') : `${xs.slice(0, -1).join(', ')} and ${xs[xs.length - 1]}`);

// One sentence (at most ~20 words) for a trade day from build.py's moves[] entry.
export function moveHeadline(m) {
  const legs = m.legs || [];
  const nm = l => shortName(l.symbol, l.name);
  const exits = legs.filter(l => l.kind === 'exit').map(nm), trims = legs.filter(l => l.kind === 'trim').map(nm);
  const opens = legs.filter(l => l.kind === 'open').map(nm), adds = legs.filter(l => l.kind === 'add').map(nm);
  const mixed = legs.filter(l => l.kind === 'mixed').map(nm);   // bought and sold one symbol the same day
  const sold = [exits.length ? `sold ${joinNames(exits)}` : '', trims.length ? `${exits.length ? 'trimmed' : 'sold some of'} ${joinNames(trims)}` : ''].filter(Boolean).join(' and ');
  const into = [opens.length ? `new position${opens.length > 1 ? 's' : ''} in ${joinNames(opens)}` : '', adds.length ? joinNames(adds) : ''].filter(Boolean).join(' and ');
  let s;
  if (sold && into) s = opens.length && !adds.length ? `We ${sold} to open ${into}.` : `We ${sold} and moved the money into ${into}.`;
  else if (sold) s = `We ${sold}.`;
  else if (opens.length && adds.length) s = `We opened ${into.replace(/ and .*$/, '')} and added to ${joinNames(adds)}.`;
  else if (opens.length) s = `We opened ${opens.length > 1 ? 'new positions' : 'a new position'} in ${joinNames(opens)}.`;
  else if (adds.length) s = `We added to ${joinNames(adds)}.`;
  else s = mixed.length ? '' : 'We made no trades.';
  if (mixed.length) s = s ? `${s.slice(0, -1)}, and bought and sold ${joinNames(mixed)}.` : `We bought and sold ${joinNames(mixed)}.`;
  if (s.split(/\s+/).length > 20) {
    const nSold = exits.length + trims.length + mixed.length, nBought = opens.length + adds.length + mixed.length;
    s = `We sold ${nSold} holding${nSold === 1 ? '' : 's'} and bought ${nBought}.`;
  }
  return s;
}

// Share of a trade day's buys that its sales paid for (0..1): the public payload carries it; the full
// payload has the dollar amounts it comes from (also used with ?amounts=hide).
export function fundedBySales(m) {
  if (m.funded_by_sales !== undefined && m.funded_by_sales !== null) return Number(m.funded_by_sales);
  const b = Number(m.bought), p = Number(m.proceeds);
  return b > 0 && Number.isFinite(p) ? Math.min(1, p / b) : null;
}

const KIND_LABEL = { exit: 'Sold all', trim: 'Trimmed', open: 'New position', add: 'Added to', mixed: 'Bought and sold' };
export const kindLabel = k => KIND_LABEL[k] || k;
// The two sides of a trade day, the same on the TV and the memo: sales (exit, trim) and buys (open,
// add, and a symbol bought and sold the same day, "mixed", which the TV used to drop).
export function legSides(m) {
  const legs = m?.legs || [];
  return { sold: legs.filter(l => l.kind === 'exit' || l.kind === 'trim'), bought: legs.filter(l => l.kind === 'open' || l.kind === 'add' || l.kind === 'mixed') };
}
// The first n and last n of a list sorted best first, with no row in both: a list shorter than 2n
// used to show the same holding as a gainer and a loser. bottom is worst first.
export function topAndBottom(sorted, n = 3) {
  const top = sorted.slice(0, n);
  return { top, bottom: sorted.slice(Math.max(top.length, sorted.length - n)).reverse() };
}
// Calendar events (tools/snapshot_calendar.py, issue #42): earnings and ex-dividend dates with their
// sources. Missing data: an empty list.
export function calendarEvents(P) {
  const raw = P.calendar_events?.events || P.calendar_events || P.events?.events || P.events || [];
  return Array.isArray(raw) ? raw.filter(e => e && e.symbol && e.date && (e.type === 'earnings' || e.type === 'ex_dividend')) : [];
}
// Events from `today` (ET date, YYYY-MM-DD) through `days` later, oldest first: calendar events plus
// the pay dates of dividends the club is still owed (status "owed": a paid one is not news). kind: earn | ex | pay.
export function upcomingEvents(P, today, days = 60) {
  const end = new Date(`${today}T12:00:00Z`); end.setUTCDate(end.getUTCDate() + days);
  const endY = end.toISOString().slice(0, 10);
  const out = [];
  for (const e of calendarEvents(P)) if (e.date >= today && e.date <= endY) out.push({ ...e, kind: e.type === 'earnings' ? 'earn' : 'ex' });
  for (const x of P.dividends || []) if (x.status === 'owed' && x.pay_date && x.pay_date >= today && x.pay_date <= endY) out.push({ symbol: x.symbol, date: x.pay_date, kind: 'pay', type: 'pay', amount: x.per_share, row: x });
  return out.sort((a, b) => a.date.localeCompare(b.date) || a.symbol.localeCompare(b.symbol));
}
// Whole calendar days from one ET date to another (both YYYY-MM-DD): 0 today, 1 tomorrow.
export const daysBetween = (a, b) => Math.round((Date.parse(`${b}T12:00:00Z`) - Date.parse(`${a}T12:00:00Z`)) / 86400000);

// Analyst ratings behind a target (buy + hold + sell), or null when the record has no split (the
// Sept 22 baseline records carry an analyst count instead), so no page prints "NaN ratings" or a 0.
export function ratingsCount(t) {
  if (!t || [t.buy, t.hold, t.sell].every(x => x === undefined || x === null)) return null;
  return [t.buy, t.hold, t.sell].reduce((a, x) => a + (Number(x) || 0), 0);
}

// What happened after a trade day: the shares sold, valued now, against the shares bought with the
// money. Percent returns since the trade, weighted by each leg's share of the money; null when a price
// is missing. prices: Map symbol -> current price (holdings and watched sold symbols).
export function swapCheck(m, prices) {
  const side = (weights, typ) => {
    let acc = 0, wsum = 0;
    for (const [sym, w] of Object.entries(weights || {})) {
      const leg = m.legs.find(l => l.symbol === sym);
      const t = leg?.trades.find(x => x.type === typ);
      const p = prices.get(sym);
      if (!t || !(p > 0)) return null;
      acc += Number(w) * (p / Number(t.price) - 1); wsum += Number(w);
    }
    return wsum > 0 ? acc / wsum : null;
  };
  const sold = side(m.sold_weights, 'sell'), bought = side(m.bought_weights, 'buy');
  return { sold, bought, edge: sold === null || bought === null ? null : bought - sold };
}

// Dividends: totals by status. Rows from payload.dividends (amount in dollars, or amount_units).
export function dividendTotals(payload) {
  const d = payload.amounts === 'shown';
  const rows = payload.dividends || [];
  const sum = f => rows.filter(f).reduce((a, r) => a + Number(d ? r.amount : r.amount_units), 0);
  return { total: sum(() => true), paid: sum(r => r.status === 'paid'), owed: sum(r => r.status !== 'paid'), count: rows.length, dollars: d };
}

// The newest recorded projection, with each holding's actual result since it was recorded and the
// pace a 12-month expectation implies for the time elapsed: (1 + E)^(days/365) - 1.
// Actual = price return since the record plus dividends per share with ex-dates after it.
export function projectionStatus(payload, prices, nowMs) {
  const rec = (payload.projections || []).at(-1);
  if (!rec) return null;
  const days = Math.max(0, (nowMs - Date.parse(rec.as_of_utc)) / 86400000);
  const pace = e => (e === null || e === undefined ? null : Math.pow(1 + Number(e), days / 365) - 1);
  const divAfter = sym => (payload.dividends || []).filter(x => x.symbol === sym && x.ex_date > rec.date).reduce((a, x) => a + Number(x.per_share), 0);
  // The public payload's records carry no exact weights (build.py): use its rounded holding weights.
  const rounded = new Map((payload.holdings || []).map(h => [h.symbol, h.weight]));
  const rows = rec.holdings.map(h => {
    const p = prices.get(h.symbol);
    const actual = p > 0 ? (p + divAfter(h.symbol)) / Number(h.price) - 1 : null;
    const med = h.target_sa?.median_implied_return;
    // A field the record does not carry is the same as null (never NaN, which printed "β NaN").
    const opt = x => (x === null || x === undefined || !Number.isFinite(Number(x)) ? null : Number(x));
    return { ...h, w: Number(h.weight ?? rounded.get(h.symbol) ?? 0), implied: opt(h.implied_return),
      medianImplied: opt(med), capm: opt(h.capm_return), beta: opt(h.beta),
      actual, analystPace: pace(h.implied_return), capmPace: pace(h.capm_return) };
  });
  const wavg = k => {
    const xs = rows.filter(r => r[k] !== null && Number.isFinite(r[k]));
    const w = xs.reduce((a, r) => a + r.w, 0);
    return w > 0 ? { value: xs.reduce((a, r) => a + r.w * r[k], 0) / w, coverage: w } : { value: null, coverage: 0 };
  };
  const port = { implied: wavg('implied'), medianImplied: wavg('medianImplied'), capm: wavg('capm'), beta: wavg('beta'), actual: wavg('actual') };
  port.typical = weightedMedian(rows.filter(r => r.implied !== null).map(r => [r.implied, r.w]));
  port.analystPace = pace(port.implied.value);
  port.capmPace = pace(port.capm.value);
  return { rec, days, rows, port };
}

// The value at which half the weight lies below: one holding with a very wide target cannot move it far.
export function weightedMedian(pairs) {
  const xs = pairs.filter(([v, w]) => Number.isFinite(v) && w > 0).sort((a, b) => a[0] - b[0]);
  const total = xs.reduce((a, [, w]) => a + w, 0);
  if (!total) return null;
  let acc = 0;
  for (const [v, w] of xs) { acc += w; if (acc >= total / 2) return v; }
  return xs.at(-1)[0];
}

// Price chart data for one holding: daily closes plus markers for each trade and the average cost
// after each trade (a step line). Statement lots have no date: the line starts at the statement.
export function positionChart(closes, holding, trades, startYmd = '2026-09-22') {
  const pts = closes.map(c => ({ t: Date.parse(`${c.date}T21:00:00Z`), y: Number(c.close), ymd: c.date })).filter(p => p.y > 0);
  const markers = trades.filter(t => t.symbol === holding.symbol).map(t => ({ t: Date.parse(t.executed_at_utc), y: Number(t.price), type: t.type, estimated: !!t.estimated }));
  const steps = (holding.avg_cost_steps || []).map(s => ({ t: s.at_utc ? Date.parse(s.at_utc) : Date.parse(`${startYmd}T13:45:00Z`), y: s.avg_cost === null ? null : Number(s.avg_cost) }));
  return { pts, markers, steps };
}

// ---------- Club vs S&P 500 race: the TV chart slide and the portfolio page chart ----------
// One point per ET date: the latest saved snapshot of that date, except that the first history point
// (the Sept 22 statement) is always kept as the base. Club = history[].twr and S&P 500 = SPY's price
// over its statement price, both cumulative from the base, so every gap is the difference of two
// cumulative returns and never a sum of daily differences. A point's status (close, today so far,
// saved before the close) comes from its time and the exchange calendar, never from `kind`.

const MONTH_NAMES = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'June', 'July', 'Aug', 'Sept', 'Oct', 'Nov', 'Dec'];
const MINUS = '−';
export const mdLabel = ymd => `${MONTH_NAMES[Number(ymd.slice(5, 7)) - 1]} ${Number(ymd.slice(8, 10))}`;
const clockEt = t => new Intl.DateTimeFormat('en-US', { timeZone: ET, hour: 'numeric', minute: '2-digit' }).format(t);

// One decimal with a real minus sign; a value that rounds to 0.0 gets no sign.
export function pct1(x) {
  const r = Math.abs(x * 100).toFixed(1);
  return `${r === '0.0' ? '' : x < 0 ? MINUS : '+'}${r}%`;
}
// The verdict for a gap in percentage points (Club minus S&P 500). Words carry the direction, not color.
export function gapText(g) {
  return isEven(g) ? 'even' : `${Math.abs(g).toFixed(1)} pts ${g > 0 ? 'ahead' : 'behind'}`;
}
// One "even" rule for every gap text (verdicts, headline, GAP row, tooltips): 0.05 pts or less.
export const isEven = g => Math.abs(g) <= 0.05;
export const gapSigned = g => (isEven(g) ? '0.0' : `${g < 0 ? MINUS : '+'}${Math.abs(g).toFixed(1)}`);

// What a saved price is, from its time alone: close, after hours, today so far (only while that
// session is still open at `nowMs`), during trading (saved before the close of a session that has
// since closed), before the open, or market closed (a weekend or holiday).
export function snapshotStatus(t, cal, nowMs) {
  const { ymd, minutes } = etParts(new Date(t));
  if (!isSession(ymd, cal)) return 'market closed';
  const close = closeAt(ymd, cal);
  if (minutes < 9 * 60 + 30) return 'before the open';
  if (minutes >= close) return minutes < close + 30 ? 'close' : 'after hours';
  const n = etParts(new Date(nowMs));
  return n.ymd === ymd && n.minutes < close ? 'today so far' : 'during trading';
}

// "Nov 20 close", "today so far, 1:17 PM", "Dec 1, 1:17 PM (before the close)".
export function pointWhen(p, { et = false } = {}) {
  const md = mdLabel(p.ymd), tm = clockEt(p.t) + (et ? ' ET' : '');
  switch (p.status) {
    case 'statement': return `${md} statement`;
    case 'close': return `${md} close`;
    case 'today so far': return `today so far, ${tm}`;
    case 'during trading': return `${md}, ${tm} (before the close)`;
    case 'after hours': return `${md}, ${tm} (after hours)`;
    case 'before the open': return `${md}, ${tm} (before the open)`;
    default: return `${md}, ${tm}`;
  }
}

// Recorded trades grouped by trade_date, one marker per date. Share counts appear only when the
// payload has them (the public one does not); "(est.)" follows each row flagged estimated.
export function tradeEvents(trades) {
  const groups = new Map();
  for (const r of trades || []) {
    if (!r || !r.trade_date || !Number.isFinite(Date.parse(r.executed_at_utc))) continue;
    if (!groups.has(r.trade_date)) groups.set(r.trade_date, []);
    groups.get(r.trade_date).push(r);
  }
  const sym = r => r.symbol.replace('/', '.');
  const est = r => (r.estimated === true ? ' (est.)' : '');
  return [...groups.entries()].map(([ymd, rows]) => {
    const sells = rows.filter(r => r.type === 'sell'), buys = rows.filter(r => r.type === 'buy');
    const sold = sells.map(r => `${Number(r.shares) > 0 ? `${Number(r.shares)} ` : ''}${sym(r)}${est(r)}`).join(' + ');
    const soldBare = sells.map(r => `${sym(r)}${est(r)}`).join(' + ');
    const bought = buys.map(r => `${sym(r)}${est(r)}`).join(' + ');
    const both = sells.length && buys.length;
    const body = (s) => both ? `sold ${s}, bought ${bought}` : sells.length ? `sold ${s}` : `bought ${bought}`;
    const md = mdLabel(ymd);
    return {
      ymd, t: Math.min(...rows.map(r => Date.parse(r.executed_at_utc))),
      estimated: rows.some(r => r.estimated === true),
      text: `${md} · ${both ? 'reallocation: ' : ''}${body(sold)}`,
      short: `${md} · ${both ? 'reallocation: ' : ''}${body(soldBare)}`,
    };
  }).sort((a, b) => a.t - b.t);
}

// The race's points, oldest first: [{t, ymd, club, spy, status, live?}], `gaps[i]` lists the NYSE
// sessions with no saved point between point i and i + 1 (null when there are none), and `events`
// are the trade markers. A live point is added, as on the old chart, when the newest quote is more
// than a minute newer than the last saved point (Club from sinceStatement, the same as the headline).
export function raceData(payload, summary, nowMs = Date.now()) {
  const cal = payload.calendar;
  const hist = (payload.history || []).filter(h => Number.isFinite(Date.parse(h.as_of_utc)));
  // A missing value is missing, not zero: Number(null) is 0, which would plot a -100% S&P 500 or a 0% club.
  const num = v => (v === null || v === undefined || v === '' ? NaN : Number(v));
  const spy0 = num(hist[0]?.spy);
  let pts = hist.map(h => {
    const spy = num(h.spy);
    return { t: Date.parse(h.as_of_utc), club: num(h.twr), spy: spy0 > 0 && spy > 0 ? spy / spy0 - 1 : NaN };
  });
  if (pts.length && summary && payload.quotes?.items?.length) {
    const newest = newestQuote(payload.quotes.items);
    if (newest > pts[pts.length - 1].t + 60000) {
      const ss = spySinceStatement(payload);
      pts.push({ t: newest, live: true, club: sinceStatement(payload, summary), spy: ss === null ? NaN : ss });
    }
  }
  pts.forEach(p => { p.ymd = etParts(new Date(p.t)).ymd; });
  // Days with a saved row that lacks a value: their dotted stretch says "incomplete", not "no prices".
  const dropped = new Set(pts.filter(p => !(Number.isFinite(p.club) && Number.isFinite(p.spy))).map(p => p.ymd));
  pts = pts.filter(p => Number.isFinite(p.club) && Number.isFinite(p.spy)).sort((a, b) => a.t - b.t);
  const [first, ...rest] = pts;
  // Each session's latest saved closing price, kept before the one-point-per-date dedupe below: a later
  // after-hours row on the same date must not hide a saved close from the month bars (monthData).
  const closes = new Map();
  for (const p of rest) {
    if (p.live || snapshotStatus(p.t, cal, nowMs) !== 'close') continue;
    const q = closes.get(p.ymd);
    if (!q || p.t >= q.t) closes.set(p.ymd, { ...p, status: 'close' });
  }
  const byDay = new Map();
  for (const p of rest) { const q = byDay.get(p.ymd); if (!q || p.t >= q.t) byDay.set(p.ymd, p); }
  pts = first ? [first, ...[...byDay.values()].sort((a, b) => a.t - b.t)] : [];
  pts.forEach((p, i) => {
    p.status = i === 0 && p === first && hist.length && p.t === Date.parse(hist[0].as_of_utc) && payload.statement?.date === p.ymd
      ? 'statement' : snapshotStatus(p.t, cal, nowMs);
  });
  const gaps = pts.slice(0, -1).map((p, i) => {
    const missing = [];
    for (let d = shiftDay(p.ymd, 1); d < pts[i + 1].ymd; d = shiftDay(d, 1)) if (isSession(d, cal)) missing.push(d);
    return missing.length ? missing : null;
  });
  const kept = new Set(pts.map(p => p.ymd));
  const partial = [...dropped].filter(d => !kept.has(d)).sort();
  // The dedupe winner is the same object as its close when the close is the date's latest row.
  for (const [d, c] of closes) { const p = pts.find(q => q.ymd === d && q.t === c.t); if (p) closes.set(d, p); }
  return { pts, gaps, partial, closes, events: tradeEvents(payload.trades), cal };
}

// What a redraw would change as the clock moves: the status of each point ("today so far" turns into
// "(before the close)" at the close with no new data). The pages redraw the race when this changes.
export const raceStatusKey = D => D.pts.map(p => p.status).join('|');
// The month bars also change with the ET month alone ("so far" turns into a finished month at midnight
// ET with no new data), so the pages compare this key, which adds the current ET month.
export const chartStatusKey = (D, nowMs) => `${raceStatusKey(D)}|${etParts(new Date(nowMs)).ymd.slice(0, 7)}`;

// Which chart view an address opens. Portfolio page ?chart=: none, "all" or the old "since" opens
// "All saved history" (the default); "week" opens "This week" when there is one, else the default;
// "month" or "months" opens the bars by month. Anything else opens the default.
const WEB_CHART = { all: 'all', since: 'all', week: 'week', month: 'month', months: 'month' };
export function webChartView(param, hasWeek) {
  const v = Object.prototype.hasOwnProperty.call(WEB_CHART, param) ? WEB_CHART[param] : 'all';
  return v === 'week' && !hasWeek ? 'all' : v;
}
// TV: the chart slide shows the all-saved-history line by default. ?panel=months pins the chart panel
// showing the bars by month; ?chart=months (or month) shows the bars on the rotating chart slide;
// ?chart=line is the default. Returns the panel to pin (as for ?panel=) and the chart mode.
export function tvChartMode(panelParam, chartParam) {
  const pinMonths = panelParam === 'months';
  return {
    panel: pinMonths ? 'chart' : panelParam || null,
    chart: pinMonths || chartParam === 'months' || chartParam === 'month' ? 'months' : 'line',
  };
}

// Rebase at point b, chain-linked: Club (1 + twr) / (1 + twr_base) - 1, S&P 500 price / base price - 1.
// g is the gap in percentage points.
export function raceWindow(D, b = 0) {
  const base = D.pts[b];
  const pts = D.pts.slice(b).map(p => {
    const c = (1 + p.club) / (1 + base.club) - 1, s = (1 + p.spy) / (1 + base.spy) - 1;
    return { ...p, c, s, g: (c - s) * 100 };
  });
  const end = pts[pts.length - 1];
  return { base, pts, gaps: D.gaps.slice(b), partial: D.partial || [], end, events: D.events.filter(e => e.t > base.t && e.t <= end.t) };
}

// One line under the verdict: the widest gap since the window's start and its date.
export function gapTrend(W) {
  const g = W.pts.map(p => p.g), last = g.length - 1;
  let k = -1;
  for (let i = 1; i <= last; i++) if (k < 0 || Math.abs(g[i]) > Math.abs(g[k])) k = i;
  if (k < 0 || Math.abs(g[k]) <= 0.05) return null;
  if (k === last) return { index: k, text: 'widest so far' };
  const was = Math.abs(g[k]).toFixed(1), now = Math.abs(g[last]).toFixed(1), md = mdLabel(W.pts[k].ymd);
  const sameSide = Math.abs(g[last]) > 0.05 && Math.sign(g[k]) === Math.sign(g[last]);
  if (!sameSide) return { index: k, text: `was ${was} ${g[k] > 0 ? 'ahead' : 'behind'} on ${md}` };
  return { index: k, text: was === now ? `near its widest (${was} on ${md})` : `narrowed from ${was} on ${md}` };
}

// "This week" chip: the last saved close before this week's first NYSE session (the week of the
// newest point). If that session has no saved close, the nearest earlier one, but only within 3
// trading days; otherwise null and the chip is hidden.
export function weekBase(D) {
  const { pts, cal } = D;
  if (pts.length < 3) return null;
  const endYmd = pts[pts.length - 1].ymd;
  let first = shiftDay(endYmd, -((weekday(endYmd) + 6) % 7));
  for (let k = 0; k < 7 && !isSession(first, cal); k++) first = shiftDay(first, 1);
  let nominal = shiftDay(first, -1);
  for (let k = 0; k < 14 && !isSession(nominal, cal); k++) nominal = shiftDay(nominal, -1);
  let b = -1;
  pts.forEach((p, i) => { if (p.ymd <= nominal && p.status === 'close') b = i; });
  if (b <= 0 || b >= pts.length - 1) return null;
  let behind = 0;
  for (let d = pts[b].ymd; d < nominal;) { d = shiftDay(d, 1); if (isSession(d, cal)) behind++; }
  return behind <= 3 ? { index: b, nominal } : null;
}

// Time to x for the race. Calendar time, except that a dotted stretch (sessions with no saved price)
// is drawn `gapScale` times its real length, so a sparse start does not squeeze the dense part. The
// pages say so under the chart. Monotonic; gapScale 1 is plain calendar time.
export function raceXScale(pts, gaps, L, R, gapScale = 1) {
  const n = pts.length;
  if (n < 2) return () => L;
  const cum = [0];
  for (let i = 0; i < n - 1; i++) cum.push(cum[i] + (pts[i + 1].t - pts[i].t) * (gaps[i] ? gapScale : 1));
  const total = cum[n - 1] || 1;
  return t => {
    let i = 0;
    while (i < n - 2 && t > pts[i + 1].t) i++;
    const span = pts[i + 1].t - pts[i].t || 1;
    const u = cum[i] + ((t - pts[i].t) / span) * (cum[i + 1] - cum[i]);
    return L + (Math.max(0, Math.min(total, u)) / total) * (R - L);
  };
}

// Draws a race window into an <svg>. o: { W, H, L, R, T, B, axisFs, evFs, clubW, spyW, gapW, gapDot,
// endR, ringW, tagDx, tagSep, tagValues, gapScale }. Sizes are in the svg's own units. Returns the scales.
export function drawRace(svg, Wn, o) {
  const NS = 'http://www.w3.org/2000/svg';
  svg.replaceChildren();
  svg.setAttribute('viewBox', `0 0 ${o.W} ${o.H}`);
  const add = (tag, attrs, text, parent = svg) => {
    const n = document.createElementNS(NS, tag);
    for (const [k, v] of Object.entries(attrs)) n.setAttribute(k, v);
    if (text !== undefined) n.textContent = text;
    parent.append(n);
    return n;
  };
  const width = (node, fs) => { let w = 0; try { w = node.getComputedTextLength(); } catch { /* not rendered */ } return w || node.textContent.length * fs * 0.56; };
  const { pts, gaps } = Wn, n = pts.length;
  const t0 = pts[0].t, t1 = pts[n - 1].t;
  const vals = pts.flatMap(p => [p.c * 100, p.s * 100]);
  const lo0 = Math.min(0, ...vals), hi0 = Math.max(0, ...vals);
  const pad = Math.max(0.4, Math.min(1.5, (hi0 - lo0) * 0.1));
  const lo = lo0 - pad, hi = hi0 + pad, range = hi - lo;
  const step = range > 30 ? 10 : range > 12 ? 5 : range > 5 ? 2 : range > 2 ? 1 : 0.5;
  const x = raceXScale(pts, gaps, o.L, o.R, o.gapScale ?? 1);
  const y = v => o.T + ((hi - v * 100) / range) * (o.B - o.T);
  const g = add('g', { class: 'rc-gridg' });
  for (let k = Math.ceil(lo / step); k * step <= hi + 1e-9; k++) {
    const v = k * step, yy = y(v / 100);
    add('line', { x1: o.L, x2: o.R, y1: yy, y2: yy, class: k === 0 ? 'rc-zero' : 'rc-grid' }, undefined, g);
    add('text', { x: o.L - o.axisFs * 0.5, y: yy, class: 'rc-axis', 'text-anchor': 'end', 'dominant-baseline': 'central' },
      k === 0 ? '0%' : `${v < 0 ? MINUS : '+'}${Math.abs(v).toFixed(step < 1 ? 1 : 0)}%`, g);
  }
  // x ticks: the start, then month starts (a short window gets its saved dates). Labels are centred
  // on their tick and dropped when they would touch a kept one; the first and last are tried first.
  const ticks = [{ t: t0, text: mdLabel(pts[0].ymd) }];
  if (t1 - t0 > 25 * 864e5) {
    const s = new Date(t0);
    for (let m = new Date(Date.UTC(s.getUTCFullYear(), s.getUTCMonth() + 1, 1, 5)); m.getTime() <= t1; m.setUTCMonth(m.getUTCMonth() + 1)) {
      ticks.push({ t: m.getTime(), text: MONTH_NAMES[m.getUTCMonth()] });
    }
  } else pts.slice(1).forEach(p => ticks.push({ t: p.t, text: mdLabel(p.ymd) }));
  const order = ticks.length > 1 ? [ticks[0], ticks[ticks.length - 1], ...ticks.slice(1, -1)] : ticks;
  const kept = [];
  for (const tk of order) {
    const tx = x(tk.t);
    const lab = add('text', { x: tx, y: o.B + o.axisFs * 1.35, class: 'rc-axis', 'text-anchor': 'middle' }, tk.text);
    const w = width(lab, o.axisFs), a = tx - w / 2, b = tx + w / 2;
    if (a < 0 || b > o.W || kept.some(([c, d]) => a < d + o.axisFs && b > c - o.axisFs)) { lab.remove(); continue; }
    kept.push([a, b]);
    add('line', { x1: tx, x2: tx, y1: o.B, y2: o.B + o.axisFs * 0.35, class: 'rc-tick' });
  }
  // trade markers: a dashed line through the plot, its label in the band above the plot
  // Newest trade first. Each label tries its full text, its short text, then the date alone, right of its line and then
  // left, and keeps the first spot that fits and does not overlap a label already placed. With no
  // such spot the label is left out; the dashed line stays.
  const placedLabels = [];
  const clear = (a0, b0) => !placedLabels.some(([c, d]) => a0 < d + o.evFs * 0.6 && b0 > c - o.evFs * 0.6);
  for (const e of [...Wn.events].reverse()) {   // newest first: the latest trade gets the most room
    const ex = x(e.t), ly = o.T - o.evFs * 0.55;
    add('line', { x1: ex, x2: ex, y1: o.T - o.evFs * 0.25, y2: o.B, class: 'rc-event' });
    const lab = add('text', { x: ex + 8, y: ly, class: 'rc-evlabel' }, e.text);
    let placed = false;
    for (const text of [e.text, e.short, mdLabel(e.ymd)]) {
      lab.textContent = text;
      const w = width(lab, o.evFs);
      if (ex + 8 + w <= o.W && clear(ex + 8, ex + 8 + w)) {
        lab.setAttribute('x', ex + 8); lab.setAttribute('text-anchor', 'start'); placedLabels.push([ex + 8, ex + 8 + w]); placed = true; break;
      }
      if (ex - 8 - w >= 0 && clear(ex - 8 - w, ex - 8)) {
        lab.setAttribute('x', ex - 8); lab.setAttribute('text-anchor', 'end'); placedLabels.push([ex - 8 - w, ex - 8]); placed = true; break;
      }
    }
    if (!placed) lab.remove();
  }
  // lines: solid runs over back-to-back sessions, dotted across sessions with no saved price, and a
  // dot on each real point next to a dotted stretch (hollow when it was saved before a close)
  const runs = []; let cur = null;
  gaps.forEach((gp, i) => { if (gp) { cur = null; return; } if (!cur) { cur = [i]; runs.push(cur); } cur.push(i + 1); });
  const touch = new Set(); gaps.forEach((gp, i) => { if (gp) { touch.add(i); touch.add(i + 1); } });
  const end = pts[n - 1], hollowEnd = end.status !== 'close';
  const solidStatus = st => st === 'close' || st === 'statement';
  for (const k of ['s', 'c']) {
    const cls = k === 'c' ? 'rc-club' : 'rc-spy', sw = k === 'c' ? o.clubW : o.spyW, f = k === 'c' ? 1 : 0.85;
    const lg = add('g', { class: `rc-series ${cls}` });
    gaps.forEach((gp, i) => gp && add('line', { x1: x(pts[i].t), y1: y(pts[i][k]), x2: x(pts[i + 1].t), y2: y(pts[i + 1][k]), class: 'rc-gap', 'stroke-width': o.gapW }, undefined, lg));
    for (const r of runs) add('polyline', { points: r.map(i => `${x(pts[i].t)},${y(pts[i][k])}`).join(' '), class: 'rc-run', 'stroke-width': sw }, undefined, lg);
    for (const i of touch) {
      if (i === n - 1) continue;
      const open = !solidStatus(pts[i].status);
      add('circle', { cx: x(pts[i].t), cy: y(pts[i][k]), r: o.gapDot * f, class: open ? 'rc-dot rc-open' : 'rc-dot', 'stroke-width': open ? o.gapDot * 0.45 : 0 }, undefined, lg);
    }
    add('circle', { cx: x(end.t), cy: y(end[k]), r: o.endR * f, class: hollowEnd ? 'rc-end rc-open' : 'rc-end', 'stroke-width': hollowEnd ? o.ringW : 0 }, undefined, lg);
  }
  // end tags, pushed apart symmetrically (with leaders) when they would overlap
  const ex = x(end.t);
  const tags = [{ k: 'c', cls: 'rc-club', name: 'Club' }, { k: 's', cls: 'rc-spy', name: 'S&P 500' }]
    .map(tg => ({ ...tg, dy: y(end[tg.k]), ty: y(end[tg.k]) })).sort((a, b) => a.dy - b.dy);
  const pushed = tags[1].ty - tags[0].ty < o.tagSep;
  if (pushed) { const mid = (tags[0].ty + tags[1].ty) / 2; tags[0].ty = mid - o.tagSep / 2; tags[1].ty = mid + o.tagSep / 2; }
  for (const tg of tags) {
    const tx = ex + o.tagDx;
    if (pushed) add('polyline', { points: `${ex + o.endR + 2},${tg.dy} ${tx - 10},${tg.ty} ${tx - 4},${tg.ty}`, class: `rc-leader ${tg.cls}` });
    add('text', { x: tx, y: tg.ty, class: `rc-tag ${tg.cls}`, 'dominant-baseline': 'central' }, o.tagValues ? `${tg.name} ${pct1(end[tg.k])}` : tg.name);
  }
  return { x, y, T: o.T, B: o.B };
}

// ---------- Club vs S&P 500 by calendar month (ET) ----------
// A month's return runs from the last saved close of the prior month to the last saved close of the
// month (status from snapshotStatus, never from `kind`): Club (1 + twr_end) / (1 + twr_base) - 1,
// S&P 500 SPY price_end / price_base - 1. A month ends at the saved close of its last NYSE session
// (raceData's `closes`, so a later after-hours or weekend row cannot hide it). When that close was not
// saved, the latest saved point on or before that session stands in (else the month's latest point),
// and every month that starts or ends on such a point is marked "†". A month starts at the point the
// month before ended on, so the months chain exactly to the all-history return. The first bar starts
// at our first saved statement; it is partial ("*") unless the statement is the close of the prior
// month's last session. The newest month ends at the newest point and is "so far" until its last
// session's close is saved. A month with no saved point is folded into the next bar, which is then
// labelled with the range ("Nov–Dec"). Months are never annualized.
//
// Headline rule (fixed): the headline is the last full month until the current month has at least
// HEADLINE_MIN_SESSIONS NYSE sessions with a saved price (live quotes do not count); after that it is
// the current month so far.
export const HEADLINE_MIN_SESSIONS = 10;
export const MONTH_FULL = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December'];
const lastDayOfMonth = ym => { const [y, m] = ym.split('-').map(Number); return new Date(Date.UTC(y, m, 0, 12)).toISOString().slice(0, 10); };
const prevMonth = ym => { const [y, m] = ym.split('-').map(Number); return m === 1 ? `${y - 1}-12` : `${y}-${String(m - 1).padStart(2, '0')}`; };
const nextMonth = ym => { const [y, m] = ym.split('-').map(Number); return m === 12 ? `${y + 1}-01` : `${y}-${String(m + 1).padStart(2, '0')}`; };
const lastSessionOf = (ym, cal) => { let d = lastDayOfMonth(ym); for (let k = 0; k < 15 && !isSession(d, cal); k++) d = shiftDay(d, -1); return d; };
const isCloseStatus = p => !p.live && (p.status === 'close' || p.status === 'statement');
// Is p the closing price of the last session of the month before ym (a clean month boundary)?
const atBoundary = (p, ym, cal) => p.ymd === lastSessionOf(prevMonth(ym), cal) && isCloseStatus(p);
// NYSE sessions moved through from base P to end E: sessions after P's date, through E's date unless
// E was saved before that session opened.
const sessionsBetween = (P, E, cal) => {
  let n = 0;
  for (let d = shiftDay(P.ymd, 1); d <= E.ymd; d = shiftDay(d, 1)) if (isSession(d, cal) && !(d === E.ymd && E.status === 'before the open')) n++;
  return n;
};

export function monthData(D, { maxMonths = 6, nowMs, minSessions = HEADLINE_MIN_SESSIONS } = {}) {
  const pts = D?.pts, cal = D?.cal, closes = D?.closes || new Map();
  if (!pts || pts.length < 2) return null;
  const ym = p => p.ymd.slice(0, 7);
  const first = pts[0], newest = pts[pts.length - 1];
  const nowYm = etParts(new Date(nowMs ?? newest.t)).ymd.slice(0, 7);
  // Months that hold a saved point, oldest first. The statement's own month is kept even with no later
  // point (its bar is then 0%), unless the statement is that month's final close (nothing to show).
  let months = [...new Set(pts.map(ym))];
  if (months.length > 1 && !pts.slice(1).some(p => ym(p) === months[0]) && ym(first) === months[0]
    && first.ymd === lastSessionOf(months[0], cal) && isCloseStatus(first)) months = months.slice(1);
  const all = [];
  let P = first;
  months.forEach((m, k) => {
    const inMonth = pts.filter(p => p !== first && ym(p) === m);
    const ls = lastSessionOf(m, cal);
    const isLast = k === months.length - 1;
    // The month's end: the saved close of its last session; else, for a finished month, the latest
    // point on or before that session; else the month's latest point (or the statement itself).
    let E = closes.get(ls) || null;
    const endExact = Boolean(E);
    const soFar = isLast && !endExact && m >= nowYm;
    if (!E && !soFar) E = [...inMonth].reverse().find(p => p.ymd <= ls) || null;
    if (!E) E = inMonth[inMonth.length - 1] || P;
    const from = k === 0 ? (ym(P) === m ? m : nextMonth(ym(P))) : nextMonth(months[k - 1]);   // a month with no saved point folds into this bar
    const span = from !== m && from < m;
    const boundary = atBoundary(P, from, cal);
    const partial = k === 0 && !boundary;
    const baseExact = k === 0 || boundary;
    const endFallback = !endExact && !soFar;
    const notes = [];
    if (partial) notes.push(`Partial month: starts at the ${pointWhen(P)}, our first saved prices.`);
    if (!baseExact) notes.push(`Starts at ${pointWhen(P)}: no closing price saved for ${mdLabel(lastSessionOf(prevMonth(from), cal))}.`);
    if (endFallback) notes.push(`Ends at ${pointWhen(E)}: no closing price saved for ${mdLabel(ls)}.`);
    if (span) notes.push(`No prices saved in ${MONTH_FULL[Number(from.slice(5, 7)) - 1]}${nextMonth(from) < m ? ' and the months after' : ''}: this bar covers ${MONTH_FULL[Number(from.slice(5, 7)) - 1]} through ${MONTH_FULL[Number(m.slice(5, 7)) - 1]}.`);
    const c = (1 + E.club) / (1 + P.club) - 1, s = (1 + E.spy) / (1 + P.spy) - 1;
    const mi = Number(m.slice(5, 7)) - 1, fi = Number(from.slice(5, 7)) - 1;
    const savedSessions = new Set(inMonth.filter(p => !p.live && isSession(p.ymd, cal) && p.status !== 'before the open').map(p => p.ymd)).size;
    all.push({
      m, from, span, base: P, end: E, c, s, g: (c - s) * 100, soFar, partial, endExact, baseExact,
      fallback: !baseExact || endFallback, mark: `${partial ? '*' : ''}${!baseExact || endFallback ? '†' : ''}`,
      notes, sessions: sessionsBetween(P, E, cal), savedSessions,
      short: span ? `${MONTH_NAMES[fi]}–${MONTH_NAMES[mi]}` : MONTH_NAMES[mi],
      full: span ? `${MONTH_FULL[fi]}–${MONTH_FULL[mi]}` : MONTH_FULL[mi],
    });
    P = E;
  });
  if (!all.length) return null;
  const total = { c: all.reduce((a, r) => a * (1 + r.c), 1) - 1, s: all.reduce((a, r) => a * (1 + r.s), 1) - 1 };
  total.g = (total.c - total.s) * 100;
  const cur = all[all.length - 1], prev = all.length > 1 ? all[all.length - 2] : null;
  let head = cur, other = null;
  if (cur.soFar && prev) {
    if (cur.savedSessions < minSessions) { head = prev; other = cur; } else other = prev;
  }
  return { rows: all.slice(-maxMonths), all, total, head, other, first, newest, minSessions };
}
export const monthName = r => (r.soFar ? `${r.full} so far` : r.full);
// "November: 0.9 pts behind the S&P 500". "even with" at 0.05 pts or less (isEven, as gapText).
export function monthVerdict(g) {
  return isEven(g) ? 'even with the S&P 500' : `${Math.abs(g).toFixed(1)} pts ${g > 0 ? 'ahead of' : 'behind'} the S&P 500`;
}
export const monthHeadline = r => `${monthName(r)}: ${monthVerdict(r.g)}`;
const days = n => `${n} trading day${n === 1 ? '' : 's'}`;
// The secondary line's lead: "December so far (1 trading day)" or "November".
export const monthLead = r => (r.soFar ? `${r.full} so far (${days(r.sessions)})` : r.full);
// The one short line under a bar's month name: "partial" or "so far, 1 trading day", else none.
export const monthSub = r => (r.partial ? 'partial' : r.soFar ? `so far, ${days(r.sessions)}` : '');
// The month in words, for tooltips and screen readers (no "*" or "†"):
// "September (partial; nearest saved price)", "December so far (1 trading day)".
export function monthSpoken(r) {
  const why = [r.soFar && days(r.sessions), r.partial && 'partial', r.fallback && 'nearest saved price'].filter(Boolean);
  return `${r.full}${r.soFar ? ' so far' : ''}${why.length ? ` (${why.join('; ')})` : ''}`;
}

// Grouped bars: a gold Club bar beside a blue S&P 500 bar per month, a neutral zero line, the gap in
// pts under each month. No red: a negative bar keeps its series color. The first month is hatched,
// the month so far is lighter and dashed. Value labels never touch each other or a neighbour: centred
// over each bar when they fit its width; else pushed apart (Club right-aligned to its bar's right
// edge, S&P 500 left-aligned to its bar's left edge) when two fit side by side in a month; else, as
// always with valuesBelow (narrow screens), stacked under the month name. The plot's right edge moves
// in so the newest month's labels are never cut off.
// o: { W, H, L, R, T, valFs, monFs, subFs, gapFs, legendFs, hatch, barStroke, maxBar, id, valuesBelow, shortSub, noDagger }.
// Returns { centers, gw, T, B, mode } for hit testing (mode: 'center' | 'side' | 'below').
export function drawMonths(svg, M, o) {
  const NS = 'http://www.w3.org/2000/svg';
  svg.replaceChildren();
  svg.setAttribute('viewBox', `0 0 ${o.W} ${o.H}`);
  const add = (tag, attrs, text, parent = svg) => {
    const n = document.createElementNS(NS, tag);
    for (const [k, v] of Object.entries(attrs)) n.setAttribute(k, v);
    if (text !== undefined) n.textContent = text;
    parent.append(n);
    return n;
  };
  // Text width in viewBox units: measured when the svg is rendered, else estimated from the font size.
  const measure = (text, cls, fs) => {
    const t = add('text', { x: 0, y: -1000, class: cls }, text);
    let w = 0; try { w = t.getComputedTextLength(); } catch { /* not rendered */ }
    t.remove();
    return w > 0 ? w : text.length * fs * 0.62;
  };
  const defs = add('defs', {});
  for (const [k, cls] of [['c', 'mb-club'], ['s', 'mb-spy']]) {
    const p = add('pattern', { id: `${o.id}-h${k}`, patternUnits: 'userSpaceOnUse', width: o.hatch, height: o.hatch, patternTransform: 'rotate(45)' }, undefined, defs);
    add('rect', { width: o.hatch, height: o.hatch, class: `${cls} mb-hbg` }, undefined, p);
    add('rect', { width: o.hatch / 2, height: o.hatch, class: `${cls} mb-hfg` }, undefined, p);
  }
  const rows = M.rows, n = rows.length;
  const shortSub = r => (r.partial ? 'partial' : r.soFar ? 'so far' : '');
  let subs = rows.map(r => (o.shortSub ? shortSub(r) : monthSub(r)));
  // A sub-label wider than its month would run into the next one: use the short form ("so far").
  if (subs.some(t => t && measure(t, 'mb-sub', o.subFs) > (o.R - o.L) / n - o.subFs)) subs = rows.map(shortSub);
  const mons = rows.map(r => `${r.short}${o.noDagger ? r.mark.replace('†', '') : r.mark}`);
  const hasSub = subs.some(Boolean);
  const valW = rows.map(r => [measure(pct1(r.c), 'mb-val mb-club', o.valFs), measure(pct1(r.s), 'mb-val mb-spy', o.valFs)]);
  const lw = Math.max(...valW.flat());
  const pad = o.valFs * 0.25;
  const geo = R => {
    const gw = (R - o.L) / n, bw = Math.min(o.maxBar || 1e9, gw * 0.34), inner = bw * 0.12;
    const mode = o.valuesBelow ? 'below' : lw + pad <= bw + inner ? 'center' : 2 * lw + inner + 2 * pad <= gw ? 'side' : 'below';
    // How far the newest month's text reaches right of its centre.
    const k = n - 1, cx = R - gw / 2;
    const reach = Math.max(
      mode === 'center' ? inner / 2 + bw / 2 + valW[k][1] / 2 : mode === 'side' ? inner / 2 + valW[k][1] : Math.max(...valW[k]) / 2,
      measure(mons[k], 'mb-mon', o.monFs) / 2, subs[k] ? measure(subs[k], 'mb-sub', o.subFs) / 2 : 0, inner / 2 + bw);
    return { gw, bw, inner, mode, over: cx + reach + 2 - o.W };
  };
  let R = o.R, G = geo(R);
  for (let i = 0; i < 3 && G.over > 0; i++) { R -= G.over; G = geo(R); }
  const { gw, bw, inner, mode } = G;
  const below = o.monFs * 1.5 + (hasSub ? o.subFs * 1.5 : 0) + (mode === 'below' ? o.valFs * 3.0 : 0) + o.gapFs * 2.0;
  const B = o.H - below;
  const vals = rows.flatMap(r => [r.c * 100, r.s * 100]);
  const lo = Math.min(0, ...vals), hi = Math.max(0, ...vals);
  const room = mode === 'below' ? o.valFs * 0.3 : o.valFs * 1.5;
  const top = o.T + (hi > 0 ? room : o.valFs * 0.3), bot = B - (lo < 0 ? room : o.valFs * 0.3);
  const y = v => top + ((hi - v) / ((hi - lo) || 1)) * (bot - top);
  if (o.legendFs) {
    let lx = o.L;
    for (const [cls, name] of [['mb-club', 'Club'], ['mb-spy', 'S&P 500 (SPY price)']]) {
      add('rect', { x: lx, y: o.T - o.legendFs * 1.25, width: o.legendFs * 0.8, height: o.legendFs * 0.8, rx: 2, class: cls });
      add('text', { x: lx + o.legendFs * 1.15, y: o.T - o.legendFs * 0.5, class: 'mb-legtext' }, name);
      lx += o.legendFs * 1.15 + measure(name, 'mb-legtext', o.legendFs) + o.legendFs * 1.4;
    }
  }
  const centers = [];
  rows.forEach((r, k) => {
    const cx = o.L + gw * (k + 0.5);
    centers.push(cx);
    const g = add('g', { class: `mb-group${r.soFar ? ' mb-sofar' : ''}${r.partial ? ' mb-partial' : ''}`, 'data-k': k });
    add('rect', { x: cx - gw / 2 + 2, y: o.T, width: gw - 4, height: o.H - o.T, class: 'mb-hit' }, undefined, g);
    for (const [k2, cls, x0] of [['c', 'mb-club', cx - inner / 2 - bw], ['s', 'mb-spy', cx + inner / 2]]) {
      const v = r[k2] * 100, y0 = y(0), y1 = y(v), h = Math.max(2, Math.abs(y1 - y0));
      const attrs = { x: x0, y: Math.min(y0, y1), width: bw, height: h, class: `mb-bar ${cls}`, 'stroke-width': o.barStroke };
      if (r.partial) attrs.style = `fill:url(#${o.id}-h${k2})`;   // a style, since the class's fill would beat an attribute
      add('rect', attrs, undefined, g);
      if (mode !== 'below') {
        const ty = v >= 0 ? Math.min(y0, y1) - o.valFs * 0.35 : Math.max(y0, y1) + o.valFs * 1.0;
        const [tx, anchor] = mode === 'center' ? [x0 + bw / 2, 'middle'] : k2 === 'c' ? [x0 + bw, 'end'] : [x0, 'start'];
        add('text', { x: tx, y: ty, 'text-anchor': anchor, class: `mb-val ${cls}` }, pct1(r[k2]), g);
      }
    }
    let ly = B + o.monFs * 1.15;
    add('text', { x: cx, y: ly, 'text-anchor': 'middle', class: 'mb-mon' }, mons[k], g);
    if (subs[k]) add('text', { x: cx, y: ly + o.subFs * 1.45, 'text-anchor': 'middle', class: 'mb-sub' }, subs[k], g);
    if (hasSub) ly += o.subFs * 1.5;
    if (mode === 'below') {
      add('text', { x: cx, y: ly + o.valFs * 1.4, 'text-anchor': 'middle', class: 'mb-val mb-club' }, pct1(r.c), g);
      add('text', { x: cx, y: ly + o.valFs * 2.85, 'text-anchor': 'middle', class: 'mb-val mb-spy' }, pct1(r.s), g);
    }
    add('text', { x: cx, y: o.H - o.gapFs * 0.45, 'text-anchor': 'middle', class: 'mb-gap' }, `${gapSigned(r.g)} pts`, g);
  });
  // The zero line goes on top of the bars, so a short bar still reads as above or below it.
  add('line', { x1: o.L, x2: R, y1: y(0), y2: y(0), class: 'mb-zero' });
  add('text', { x: o.L - o.gapFs * 0.4, y: o.H - o.gapFs * 0.45, 'text-anchor': 'end', class: 'mb-gaplab' }, 'Gap');
  return { centers, gw, T: o.T, B, mode };
}

// Sort table rows by one column. Numbers compare as numbers and text as text (with numbers inside text in
// order, so "Dec 9" comes before "Dec 10"); a missing value (null, undefined, '', NaN) goes last in either
// direction, so flipping the order never brings the blanks to the top; ties keep a stable order by `tie`.
// dir: 1 ascending, -1 descending.
export function sortRows(rows, get, dir, tie = r => r.symbol ?? '') {
  const missing = v => v === null || v === undefined || v === '' || (typeof v === 'number' && !Number.isFinite(v));
  const tieCmp = (a, b) => String(tie(a)).localeCompare(String(tie(b)), 'en', { numeric: true });
  return [...rows].sort((a, b) => {
    const x = get(a), y = get(b), mx = missing(x), my = missing(y);
    if (mx || my) return mx && my ? tieCmp(a, b) : mx ? 1 : -1;
    const c = typeof x === 'number' && typeof y === 'number' ? x - y : String(x).localeCompare(String(y), 'en', { numeric: true });
    return c * dir || tieCmp(a, b);
  });
}
