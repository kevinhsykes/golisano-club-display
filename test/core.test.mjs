// node --test test/   (run `python build.py` first; uses web/data/portfolio.json)
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { compute, marketStatus, freshness, mergeQuotes, historySeries, comparisonSeries, sinceStatement, spySinceStatement, sinceTotal, spyTotal, sinceSeries, hundredStory, costBasisWalk, costBasisStory, positionNotes, isNew, totalGain, selectNews, tickerNews, ago, agoShort,
  raceData, raceWindow, raceXScale, gapTrend, weekBase, snapshotStatus, pointWhen, tradeEvents, gapText, pct1, raceStatusKey,
  monthData, monthHeadline, monthLead, monthVerdict, monthSpoken, HEADLINE_MIN_SESSIONS, chartStatusKey, gapSigned, drawMonths,
  webChartView, tvChartMode, noticeLine, alarmText, priceNotice, SAVED_NOTICE, sortRows } from '../web/core.js';

import { fitHeight } from '../web/charts.js';
import { seenStatus, STATUS_LABEL } from '../web/core.js';
import { prevTradingDay } from '../web/analytics.js';

const load = f => JSON.parse(readFileSync(new URL(`../web/data/${f}`, import.meta.url), 'utf8'));
const full = () => load('portfolio.json');
// Tests pin the Oct 9 snapshot (now in history) so they don't change with each refresh.
const OCT9 = JSON.parse(readFileSync(new URL('../data/source/historical-quotes.json', import.meta.url), 'utf8'))
  .find(h => h.collected_at_utc === '2026-10-09T14:44:50Z');
// Council round 4 (Astra): a test that needs a named day's saved data skips, naming what is missing, only when
// the live data lacks it (the automatic price refresh runs these tests); with the data there, it always runs.
const NO_INPUTS = "the live data lacks this test's inputs: ";
const OCT9_SKIP = OCT9 ? false : NO_INPUTS + 'no snapshot collected 2026-10-09T14:44:50Z in historical-quotes.json';
// Holdings as of Oct 9: the statement positions, read from positions.json, so trades recorded
// later (including a position sold in full) do not change these figures.
const OPENING = JSON.parse(readFileSync(new URL('../data/source/positions.json', import.meta.url), 'utf8'))
  .opening_positions;
const oct9 = () => {
  const p = full();
  const syms = new Set(OCT9.quotes.map(q => q.symbol));
  const meta = new Map(p.holdings.map(h => [h.symbol, h]));
  p.holdings = OPENING.filter(o => syms.has(o.symbol)).map(o => {
    const { opened, stop, ...rest } = meta.get(o.symbol) ?? { symbol: o.symbol, type: 'stock' };
    return { ...rest, shares: o.shares, cost_basis: o.cost_basis,
      avg_cost: (Number(o.cost_basis) / Number(o.shares)).toFixed(6) };
  });
  p.realized = [];
  p.quotes = { collected_at_utc: OCT9.collected_at_utc, items: OCT9.quotes };
  return p;
};
const at = iso => new Date(iso);

test('Oct 9 snapshot matches the published Oct 9 figures to the cent', { skip: OCT9_SKIP }, () => {
  const s = compute(oct9());
  assert.equal(s.total.toFixed(2), '109481.42');
  assert.equal(s.cost.toFixed(2), '100831.99');
  assert.equal(s.gain.toFixed(2), '8649.43');
  assert.equal((s.gainPct * 100).toFixed(2), '8.58');
  assert.equal(s.rows.length, 18);
  assert.equal(s.rows.reduce((a, r) => a + r.weight, 0).toFixed(10), '1.0000000000');
});

// The public payload is approximate on purpose: exact percentages give the share counts back
// (test/test_public_privacy.py attacks it). Its figures must stay within the rounding of the exact ones.
const ROUNDING = 0.005;   // half a weight step (1 point), half a holding-gain step (1%), plus the drift since

test('public payload carries no shares, basis or dollar history, and its percentages are close to the exact ones', () => {
  let pub;
  try { pub = load('portfolio.public.json'); } catch { return; } // built with --public
  assert.equal(pub.amounts, 'hidden');
  // cash is a dollar amount: the full payload carries the latest reported balance, the public one never does
  assert.equal(pub.cash, null);
  assert.match(pub.disclosure, /Cash and unrecorded fees are not included/);
  assert.equal(full().cash.balance, '406.00');
  assert.match(full().disclosure, /Cash is the balance reported on Dec 9\. Dividends are included/);
  // D12: dividends come from public records, with no statement to check against. The full payload's
  // return includes them (history[].twr_total); the public one has no amounts, so its return is price only.
  assert.match(full().disclosure, /Dividends are included, worked out from public records/);
  assert.match(full().disclosure, /no brokerage statement to check against: the only one on record is from Sept 22/);
  assert.match(pub.disclosure, /they are not in these approximate figures, whose return is price only/);
  for (const d of [full().disclosure, pub.disclosure]) assert.doesNotMatch(d, /receives no statements/);
  for (const h of pub.holdings) { assert.equal(h.shares, undefined); assert.equal(h.cost_basis, undefined); }
  // Trade log, flows and realized gains carry no share counts or dollar amounts in the public build.
  assert.ok(pub.trades.length >= 3);
  for (const t of pub.trades) for (const k of ['shares', 'amount', 'fees', 'realized_gain', 'cost_removed']) assert.equal(t[k], undefined, k);
  for (const f of pub.flows) assert.equal(f.amount, undefined);
  for (const r of pub.realized) { assert.equal(r.gain, undefined); assert.equal(r.proceeds, undefined); }
  for (const h of pub.history) for (const k of ['cost', 'spy_shares', 'spy_cost', 'flow', 'realized', 'sold_cost']) assert.equal(h[k], undefined, k);
  assert.equal(pub.statement.value, null);
  assert.ok(pub.history.every(p => p.value === undefined));
  // No field in any unit that is proportional to shares or dollars.
  const text = JSON.stringify(pub);
  for (const k of ['units', 'shares_units', 'amount_units', 'gain_units', 'cost_units', 'units_value', 'avg_cost', '"index"']) assert.ok(!text.includes(k), k);
  assert.deepEqual(pub.flows, []); assert.deepEqual(pub.realized, []);
  assert.equal(pub.approx.weight_step, '0.01');
  for (const h of pub.holdings) assert.equal(Number(h.weight) * 100 % 1, 0, `${h.symbol} weight ${h.weight} is on the 1-point step`);
  const a = compute(full()), b = compute(pub);
  assert.equal(b.approx, true);
  assert.ok(Math.abs(a.gainPct - b.gainPct) < ROUNDING, `gain ${a.gainPct} vs ${b.gainPct}`);
  assert.ok(Math.abs(a.dayPct - b.dayPct) < 0.001, `day ${a.dayPct} vs ${b.dayPct}`);
  for (const r of a.rows) {
    const x = b.rows.find(y => y.symbol === r.symbol);
    assert.ok(Math.abs(r.weight - x.weight) < ROUNDING + 0.001, `${r.symbol} weight ${r.weight} vs ${x.weight}`);
    assert.ok(Math.abs(r.costPct - x.costPct) < ROUNDING + 0.001, `${r.symbol} gain ${r.costPct} vs ${x.costPct}`);
  }
  assert.match(pub.disclosure, /Figures are approximate: weights are rounded to 1 point/);
});

test('market clock: regular hours, weekend, holiday and early close (ET)', () => {
  const cal = full().calendar;
  assert.equal(marketStatus(at('2026-10-21T15:40:00Z'), cal).state, 'open');     // Wed 11:40 AM
  assert.equal(marketStatus(at('2026-10-21T13:00:00Z'), cal).state, 'pre');      // 9:00 AM
  assert.equal(marketStatus(at('2026-10-21T21:30:00Z'), cal).state, 'after');    // 5:30 PM
  assert.equal(marketStatus(at('2026-10-24T15:00:00Z'), cal).state, 'closed');   // Saturday
  const tg = marketStatus(at('2026-11-26T15:00:00Z'), cal);                     // Thanksgiving
  assert.equal(tg.state, 'closed'); assert.equal(tg.holiday, true);
  assert.equal(tg.lastClosedSession, '2026-11-25');
  const bf = marketStatus(at('2026-11-27T18:30:00Z'), cal);                     // 1:30 PM day after
  assert.equal(bf.state, 'after'); assert.equal(bf.earlyClose, '13:00');
  assert.equal(marketStatus(at('2026-03-09T13:45:00Z'), cal).state, 'open');     // after DST start, 9:45 AM EDT
});

test('freshness: live, stale during session, mid-session prices after close, closing prices', { skip: OCT9_SKIP }, () => {
  const p = oct9(), cal = p.calendar, q = p.quotes.items;
  const f = iso => freshness(q, marketStatus(at(iso), cal), at(iso)).level;
  assert.equal(f('2026-10-09T14:52:00Z'), 'live');    // 13 min after newest quote
  assert.equal(f('2026-10-09T15:30:00Z'), 'stale');   // 51 min, market open
  assert.equal(f('2026-10-09T21:00:00Z'), 'stale');   // after close, prices are from 10:39 AM
  assert.equal(f('2026-10-21T15:40:00Z'), 'stale');   // 12 days old
  const closing = q.map(x => ({ ...x, provider_update_at_utc: '2026-10-09T20:00:00Z' }));
  assert.equal(freshness(closing, marketStatus(at('2026-10-10T15:00:00Z'), cal), at('2026-10-10T15:00:00Z')).level, 'closed');
  // One symbol stuck two hours behind the rest flags the board by name, even though the newest quote is fresh.
  const fresh = q.map(x => ({ ...x, provider_update_at_utc: '2026-10-09T15:25:00Z' }));
  fresh[3] = { ...fresh[3], provider_update_at_utc: '2026-10-09T13:35:00Z' };
  const stuck = freshness(fresh, marketStatus(at('2026-10-09T15:30:00Z'), cal), at('2026-10-09T15:30:00Z'));
  assert.equal(stuck.level, 'stale');
  assert.match(stuck.reason, new RegExp('^' + fresh[3].symbol + ' has not updated'));
});

test('the line under the top bar starts with the notice: before data, with no quotes, ok, note and alarm (D7)', { skip: OCT9_SKIP }, () => {
  const p = oct9(), cal = p.calendar, q = p.quotes.items;
  const n = iso => priceNotice(freshness(q, marketStatus(at(iso), cal), at(iso)), marketStatus(at(iso), cal));
  const ok = n('2026-10-09T14:52:00Z'), note = n('2026-10-09T21:00:00Z'), alarm = n('2026-10-09T15:30:00Z');
  assert.deepEqual([ok.tone, note.tone, alarm.tone], ['ok', 'note', 'alarm']);
  assert.equal(SAVED_NOTICE, 'Saved prices, not a live feed');
  assert.equal(noticeLine(null, null), SAVED_NOTICE);                                     // before the data loads
  assert.equal(noticeLine({ quotes: { items: [] } }, null), SAVED_NOTICE);                // no quotes yet
  for (const x of [ok, note, alarm]) assert.ok(noticeLine(p, x).startsWith(`${SAVED_NOTICE} · `), noticeLine(p, x));
  assert.match(noticeLine(p, alarm), /^Saved prices, not a live feed · not updating · quotes /);
  assert.ok(alarmText(p, alarm).startsWith(`${SAVED_NOTICE}. `), 'the alarm banner keeps the notice');
  // A licensed feed's delay notice (README, "Display rules") takes the same first place.
  const lic = { ...p, quotes: { ...p.quotes, meta: { delay_minutes: 15, attribution: 'Data provided by X' } } };
  assert.ok(noticeLine(lic, ok).startsWith('Prices delayed 15 minutes · Data provided by X · '));
});

test('after the calendar runs out, a holiday or an early close reads as Market closed; an outage does not (#47)', () => {
  // A calendar that ended 2026-12-31: 2027 holidays and early closes are unknown to it.
  const ran = { range: ['2026-01-01', '2026-12-31'], weekday_holidays: [], early_closes: {} };
  const qs = iso => ['AAA', 'BBB'].map(symbol => ({ symbol, provider_update_at_utc: iso }));
  const look = (iso, quoted) => {
    const items = qs(quoted), st = seenStatus(marketStatus(at(iso), ran), items, at(iso));
    const fr = freshness(items, st, at(iso)), n = priceNotice(fr, st);
    return [STATUS_LABEL[st.state], fr.level, n.tone];
  };
  const closed = ['Market closed', 'closed', 'ok'];
  // MLK Day 2027 (Mon Jan 18), last prices from Friday's 4 PM close: noon, 9 PM, and Tuesday 8 AM.
  assert.equal(marketStatus(at('2027-01-18T17:00:00Z'), ran).state, 'open');       // what the clock alone says
  assert.deepEqual(look('2027-01-18T17:00:00Z', '2027-01-15T21:00:00Z'), closed);
  assert.deepEqual(look('2027-01-19T02:00:00Z', '2027-01-15T21:00:00Z'), closed);
  assert.deepEqual(look('2027-01-19T13:00:00Z', '2027-01-15T21:00:00Z'), ['Pre-market', 'closed', 'ok']);
  // Good Friday 2027 (Mar 26): Saturday noon, last prices Thursday's close.
  assert.deepEqual(look('2027-03-27T16:00:00Z', '2027-03-25T20:00:00Z'), closed);
  // Day after Thanksgiving 2027 (Nov 26, 1 PM close), prices stopped at 1 PM: "After hours" at 3 PM and
  // 4:30 PM (as on a known early-close day), "Market closed" at 9 PM and on Saturday.
  assert.deepEqual(look('2027-11-26T20:00:00Z', '2027-11-26T18:00:00Z'), ['After hours', 'closed', 'ok']);
  assert.deepEqual(look('2027-11-26T21:30:00Z', '2027-11-26T18:00:00Z'), ['After hours', 'closed', 'ok']);
  assert.deepEqual(look('2027-11-27T02:00:00Z', '2027-11-26T18:00:00Z'), closed);
  assert.deepEqual(look('2027-11-27T17:00:00Z', '2027-11-26T18:00:00Z'), closed);
  // Outages still show: prices stopped at 11 AM the same day, or a close two sessions old, stay a red alarm.
  assert.deepEqual(look('2027-01-19T18:00:00Z', '2027-01-19T16:00:00Z'), ['Market open', 'stale', 'alarm']);
  assert.deepEqual(look('2027-01-21T17:00:00Z', '2027-01-19T21:00:00Z'), ['Market open', 'stale', 'alarm']);
  // A normal day with fresh prices stays open and live; no "calendar needs updating" alarm.
  assert.deepEqual(look('2027-01-19T15:00:00Z', '2027-01-19T14:50:00Z'), ['Market open', 'live', 'ok']);
  // Inside the calendar's range nothing changes.
  const cal = full().calendar, inRange = marketStatus(at('2026-10-09T15:30:00Z'), cal);
  assert.equal(seenStatus(inRange, qs('2026-10-09T14:00:00Z'), at('2026-10-09T15:30:00Z')), inRange);
});

test('the NYSE calendar file: sorted weekdays inside its range, starting on January 1 (#47)', () => {
  const cal = JSON.parse(readFileSync(new URL('../data/source/xnys-calendar.json', import.meta.url), 'utf8'));
  const [from, to] = cal.range;
  assert.match(from, /^\d{4}-01-01$/);
  assert.match(cal.source, /^exchange_calendars \S+ XNYS$/);
  for (const list of [cal.weekday_holidays, Object.keys(cal.early_closes)]) {
    assert.deepEqual([...list].sort(), list);
    for (const d of list) {
      assert.ok(d >= from && d <= to, `${d} is outside ${from}..${to}`);
      assert.ok(new Date(`${d}T12:00:00Z`).getUTCDay() % 6 !== 0, `${d} is a weekend day`);
    }
  }
  for (const t of Object.values(cal.early_closes)) assert.match(t, /^(0\d|1[0-5]):[0-5]\d$/);
  for (const d of Object.keys(cal.early_closes)) assert.ok(!cal.weekday_holidays.includes(d), `${d} is both a holiday and an early close`);
});

test('mergeQuotes keeps last good prices on incomplete or older snapshots', { skip: OCT9_SKIP }, () => {
  const p = oct9();
  const before = JSON.stringify(p.quotes);
  // Dated after every saved history point, so the merged prices are the newest observation.
  const lastSaved = Math.max(...p.history.map(h => Date.parse(h.as_of_utc)));
  const day = 86400000, iso = ms => new Date(ms).toISOString().replace('.000Z', 'Z');
  const newer = { schema: 'portfolio-quotes.v1', collected_at_utc: iso(lastSaved + day),
    quotes: p.quotes.items.map(x => ({ ...x, provider_update_at_utc: iso(lastSaved + day - 120000) })) };
  assert.equal(mergeQuotes(p, { ...newer, quotes: newer.quotes.slice(1) }), false);
  assert.equal(mergeQuotes(p, { ...newer, quotes: newer.quotes.map(x => ({ ...x, provider_update_at_utc: '2026-10-01T14:00:00Z' })) }), false);
  assert.equal(mergeQuotes(p, { ...newer, quotes: newer.quotes.map((x, i) => (i ? x : { ...x, price: '0' })) }), false);
  assert.equal(JSON.stringify(p.quotes), before);
  assert.equal(mergeQuotes(p, newer), true);
  const pts = historySeries(p, compute(p));
  assert.equal(pts[pts.length - 1].kind, 'live');
});

test('comparison chart starts from the statement gain over cost, not zero', () => {
  const p = full();
  const [port, spy, picks] = comparisonSeries(p, compute(p));
  assert.equal((port.points[0].y * 100).toFixed(2), '8.97');   // $9,040.18 / $100,831.99
  assert.equal((spy.points[0].y * 100).toFixed(2), '10.81');   // SPY statement gain / its cost
  assert.equal((picks.points[0].y * 100).toFixed(2), '7.18');
  // Public payload: the same start, rounded (portfolio and picks to 0.1%, a holding's gain to 1%).
  const b = load('portfolio.public.json');
  const [bp, bs, bk] = comparisonSeries(b, compute(b));
  assert.deepEqual([bp, bs, bk].map(x => (x.points[0].y * 100).toFixed(2)), ['9.00', '11.00', '7.20']);
});

// ---------- recorded trades (MU and CAT bought 2026-11-11) ----------

test('a recorded buy adds the position now but leaves earlier history points unchanged', () => {
  const p = full();
  const mu = p.holdings.find(h => h.symbol === 'MU');
  assert.equal(mu.shares, '7');
  assert.equal(mu.cost_basis, '5772.90');
  assert.equal(mu.opened.price, '824.70');
  // MU's stop is a proposal (status "proposed"), so it stays off the holdings; the trade log keeps it.
  assert.equal(mu.stop, undefined);
  assert.equal(p.trades.find(t => t.id === '2026-11-11-buy-MU').stop.status, 'proposed');
  assert.equal(p.holdings.find(h => h.symbol === 'CAT').stop, undefined);
  const before = p.history.filter(h => h.as_of_utc < '2026-11-11T17:54:00Z');
  assert.ok(before.length > 5);
  for (const h of before) { assert.equal(h.cost, '100831.99'); assert.equal(h.flow, '0.00'); }
  const after = p.history.filter(h => h.as_of_utc >= '2026-11-11T17:54:00Z' && h.as_of_utc < '2026-12-09T17:35:00Z');
  // Reallocation: 14 SPY sold (estimated 761.31 at 12:54 PM ET) funds the buys.
  // cost = 100,831.99 + 5,772.90 + 4,868.32 - 9,783.48 (SPY average cost removed)
  for (const h of after) { assert.equal(h.cost, '101689.73'); assert.equal(h.spy_shares, '57'); assert.equal(h.realized, '874.86'); }
  assert.equal(after[0].flow, '-17.12');                                // 10,641.22 bought - 10,658.34 sold
  assert.equal(p.holdings.find(h => h.symbol === 'SPY').shares, '57');
  assert.equal(p.realized[0].estimated, true);
  // Dec 9: RDDT and DOCN sold in full, GOOGL and NVDA added to (not new positions)
  for (const s of ['RDDT', 'DOCN']) assert.equal(p.holdings.find(h => h.symbol === s), undefined);
  for (const s of ['GOOGL', 'NVDA']) assert.equal(p.holdings.find(h => h.symbol === s).opened, undefined);
});

test('Dec 9 includes the moves of RDDT and DOCN up to their complete sales', t => {
  const p = full();
  // Rebuild the Dec 9 holdings so a later trade cannot change this replay.
  const sizes = new Map(OPENING.map(h => [h.symbol, Number(h.shares)]));
  for (const tr of p.trades.filter(tr => tr.trade_date <= '2026-12-09')) {
    sizes.set(tr.symbol, (sizes.get(tr.symbol) || 0) + (tr.type === 'buy' ? 1 : -1) * Number(tr.shares));
  }
  p.holdings = [...sizes].filter(([, shares]) => shares).map(([symbol, shares]) => ({ symbol, shares }));
  p.daily = { dates: ['2026-12-08'], value: ['97604.99'] };
  p.quotes.items = p.holdings.map(({ symbol }) => ({ symbol }));
  for (const q of p.quotes.items) {
    const bars = load('history/' + q.symbol.replace('/', '-') + '.json').closes;
    const close = date => bars.find(b => b.date === date)?.close;
    const price = close('2026-12-09'), prev = close('2026-12-08');
    if (!price || !prev) return t.skip(NO_INPUTS + q.symbol + ' Dec 8 or 9 close');
    Object.assign(q, { price, previous_close: prev, provider_update_at_utc: '2026-12-09T21:00:00Z' });
  }
  // $98,624.19 at the close, less $97,604.99 at the previous close and $425.48 net purchases.
  assert.equal(compute(p).dayChange.toFixed(2), '593.72');
});

test('a price with half a cent counts in full, as in the saved history', () => {
  // Dec 23, 2026: SOFI closed at 13.305. The page took 13.31 for 260 shares, $1.30 more than the closing point.
  const p = full(), h = p.holdings.find(x => x.symbol === 'SPY');
  const q = p.quotes.items.find(x => x.symbol === 'SPY');
  const priced = price => { q.price = price; return compute(p).rows.find(r => r.symbol === 'SPY').value; };
  assert.equal(priced('13.305').toFixed(4), (Number(h.shares) * 13.305).toFixed(4));
  assert.equal(priced('1079.5699').toFixed(4), (Number(h.shares) * 1079.5699).toFixed(4));
});

test('a sale is not a loss: gain vs cost includes realized gain, in both payloads', () => {
  const a = full(), s = compute(a), tg = totalGain(a, s);
  assert.notEqual(tg.realized, 0);
  assert.ok(Math.abs(tg.gain - s.gain - tg.realized) < 1e-9);
  // The public payload has no realized amounts: its gain vs net money put in was rounded with them in it.
  const b = load('portfolio.public.json'), sb = compute(b), tb = totalGain(b, sb);
  assert.equal(tb.realized, null);
  assert.ok(Math.abs(tb.realizedShare - tg.realized / (s.cost + tg.soldCost)) < 0.0005);
  for (const [p, sum, t] of [[a, s, tg], [b, sb, tb]]) {
    const [port] = comparisonSeries(p, sum);
    assert.equal(port.points[port.points.length - 1].y.toFixed(6), t.pct.toFixed(6));
  }
  assert.ok(Math.abs(tg.pct - tb.pct) < ROUNDING, `${tg.pct} vs ${tb.pct}`);
});

test('return since the statement is time-weighted: a purchase is not counted as gain', () => {
  const p = full(), s = compute(p);
  const twr = sinceStatement(p, s);
  const naive = s.total / Number(p.statement.value) - 1;
  assert.ok(Math.abs(twr) < 0.25);
  // Net flow is -$17.12 (reallocation), so TWR and value/statement now differ only by that.
  assert.ok(Math.abs(naive - twr) < 0.01, `naive ${naive} vs twr ${twr}`);
  // The public payload's return is the rounded weights' return: within the rounding of the exact one.
  const b = sinceStatement(load('portfolio.public.json'), compute(load('portfolio.public.json')));
  assert.ok(Math.abs(twr - b) < ROUNDING, `${twr} vs ${b}`);
});

test('live link: a trade after the last saved point is a flow, not a jump', () => {
  // Synthetic: last saved point worth 100 with TWR +10%; then 50 is added (a buy) and nothing moves.
  const p = { statement: { value: '90.91' }, history: [{ as_of_utc: '2026-11-12T15:00:00Z', value: '100', twr: '0.10' }],
    flows: [{ effective_utc: '2026-11-12T15:30:00Z', amount: '50' }],
    quotes: { items: [{ provider_update_at_utc: '2026-11-12T16:00:00Z' }] } };
  assert.equal(sinceStatement(p, { dollars: true, total: 150 }).toFixed(6), '0.100000');
  assert.equal(sinceStatement(p, { dollars: true, total: 165 }).toFixed(6), '0.210000');   // +10% on top
  // Without the flow the same total would be a fake +65%: the guard must fail without it.
  assert.equal(sinceStatement({ ...p, flows: [] }, { dollars: true, total: 150 }).toFixed(6), '0.650000');
  // A flow dated after the newest quote is not applied yet.
  const early = { ...p, quotes: { items: [{ provider_update_at_utc: '2026-11-12T15:10:00Z' }] } };
  assert.equal(sinceStatement(early, { dollars: true, total: 100 }).toFixed(6), '0.100000');
});

test('stop-loss distance: ok, near (within 5%), hit', () => {
  const h = { stop: { price: '659.76' }, opened: { price: '824.70', executed_at_utc: '2026-11-11T17:54:00Z' } };
  assert.equal(positionNotes(h, 824.70).stopLevel, 'ok');
  assert.equal(positionNotes(h, 824.70).stopGap.toFixed(4), '0.2000');
  assert.equal(positionNotes(h, 690).stopLevel, 'near');
  assert.equal(positionNotes(h, 659.76).stopLevel, 'hit');
  assert.equal(positionNotes(h, 600).stopLevel, 'hit');
  assert.equal(positionNotes(h, 907.17).sinceBuy.toFixed(4), '0.1000');
  assert.deepEqual(positionNotes({}, 10), {});
  const r = { openedAt: Date.parse('2026-11-11T17:54:00Z') };
  assert.equal(isNew(r, Date.parse('2026-11-12T00:00:00Z')), true);
  assert.equal(isNew(r, Date.parse('2026-11-26T00:00:00Z')), false);
  assert.equal(isNew({}, Date.parse('2026-11-12T00:00:00Z')), false);
});

test('comparison chart: the buy does not move earlier points; latest point uses the new cost', t => {
  const p = full();
  const [port] = comparisonSeries(p, compute(p));
  const nov10 = p.history.findIndex(h => h.date === '2026-11-10');
  if (nov10 < 0) return t.skip(NO_INPUTS + 'no 2026-11-10 point in the saved history');
  assert.equal(port.points[nov10].y.toFixed(6), (Number(p.history[nov10].value) / 100831.99 - 1).toFixed(6));
});

test("today's change for a position bought today starts from the buy price, not yesterday's close", () => {
  const p = full();
  const mu = p.holdings.find(h => h.symbol === 'MU');
  const q = p.quotes.items.find(x => x.symbol === 'MU');
  // A quote in the buy session after the fill: day value counts from $824.70.
  q.provider_update_at_utc = '2026-11-11T19:00:00Z'; q.price = '830.00'; q.previous_close = '725.11';
  let r = compute(p).rows.find(x => x.symbol === 'MU');
  assert.equal(r.boughtToday, true);
  assert.equal(r.dayValue.toFixed(2), ((830 - 824.70) * 7).toFixed(2));
  assert.ok(r.stockDayPct > 0.14);                     // the stock's own move (tape) is kept separately
  assert.equal(r.dayPct.toFixed(6), (((830 - 824.70) * 7) / (824.70 * 7)).toFixed(6)); // Day % uses the same base as Day $
  // Next session: yesterday's close is the baseline again.
  q.provider_update_at_utc = '2026-11-12T15:00:00Z'; q.previous_close = '830.00'; q.price = '840.00';
  r = compute(p).rows.find(x => x.symbol === 'MU');
  assert.equal(r.boughtToday, false);
  assert.equal(r.dayValue.toFixed(2), (10 * 7).toFixed(2));
  assert.equal(mu.opened.date, '2026-11-11');
});

test("shares sold today count their move from yesterday's close up to the sale", () => {
  const p = full();
  const q = p.quotes.items.find(x => x.symbol === 'SPY');
  q.provider_update_at_utc = '2026-11-11T19:00:00Z'; q.price = '762.00'; q.previous_close = '750.00';
  const r = compute(p).rows.find(x => x.symbol === 'SPY');
  // 57 held now + 14 sold at 761.31: (57 x 762 + 14 x 761.31) - 71 x 750
  assert.equal(r.dayValue.toFixed(2), (57 * 762 + 14 * 761.31 - 71 * 750).toFixed(2));
  assert.equal(r.stockDayPct.toFixed(6), (762 / 750 - 1).toFixed(6));
  // The public payload has no trade sizes, so its day on SPY is the stock's own move.
  const pub = load('portfolio.public.json');
  const qp = pub.quotes.items.find(x => x.symbol === 'SPY');
  Object.assign(qp, { provider_update_at_utc: '2026-11-11T19:00:00Z', price: '762.00', previous_close: '750.00' });
  assert.equal(compute(pub).rows.find(x => x.symbol === 'SPY').dayPct.toFixed(6), (762 / 750 - 1).toFixed(6));
});

test('a reallocation at unchanged prices leaves gain % unchanged', () => {
  // Before: 100 X, cost 10,000, price 110. After: all X sold at 110 (realized +1,000), 11,000 of Y bought at 110.
  const q = (sym, price) => ({ symbol: sym, price: String(price), previous_close: String(price), provider_update_at_utc: '2026-11-12T15:00:00Z' });
  const before = { amounts: 'shown', holdings: [{ symbol: 'X', shares: '100', cost_basis: '10000', avg_cost: '100' }], quotes: { items: [q('X', 110)] } };
  const after = { amounts: 'shown', holdings: [{ symbol: 'Y', shares: '100', cost_basis: '11000', avg_cost: '110' }], quotes: { items: [q('Y', 110)] },
    realized: [{ executed_at_utc: '2026-11-12T14:00:00Z', gain: '1000', cost: '10000' }] };
  const a = totalGain(before, compute(before)), b = totalGain(after, compute(after));
  assert.equal(a.gain, 1000); assert.equal(b.gain, 1000);
  assert.equal(a.pct.toFixed(6), '0.100000');
  assert.equal(b.pct.toFixed(6), '0.100000');
  // The reviewed bug divided by cost + sold cost: 1000 / 21000.
  assert.notEqual(b.pct.toFixed(6), (1000 / 21000).toFixed(6));
});

test('day % does not count money moved from a sale into a same-day buy twice', () => {
  // 100 X at 100 yesterday. Today X is 101 (+1%): sell 50 X at 101, put the 5,050 into 101 Y at 50 (flat).
  // The portfolio made 100 on 10,000 = 1%. The reviewed bug divided by 10,000 + 5,050.
  const t = '2026-11-12T15:00:00Z', q = '2026-11-12T16:00:00Z';
  const p = { amounts: 'shown',
    holdings: [{ symbol: 'X', shares: '50', cost_basis: '5000', avg_cost: '100' }, { symbol: 'Y', shares: '101', cost_basis: '5050', avg_cost: '50' }],
    quotes: { items: [{ symbol: 'X', price: '101', previous_close: '100', provider_update_at_utc: q },
                      { symbol: 'Y', price: '50', previous_close: '50', provider_update_at_utc: q }] },
    trades: [{ type: 'sell', symbol: 'X', shares: '50', price: '101', executed_at_utc: t },
             { type: 'buy', symbol: 'Y', shares: '101', price: '50', executed_at_utc: t }] };
  const s = compute(p);
  assert.equal(s.dayChange.toFixed(2), '100.00');
  assert.equal(s.dayPct.toFixed(6), '0.010000');
  assert.notEqual(s.dayPct.toFixed(6), (100 / 15050).toFixed(6));
  // New money (a buy with no sale) is still part of the base.
  p.trades = [p.trades[1]]; p.holdings[0].shares = '100';
  const s2 = compute(p);
  assert.equal(s2.dayBase.toFixed(2), (100 * 100 + 5050).toFixed(2));
});

test('total returns carry dividends to the newest quote and count only SPY payouts for SPY', () => {
  // Synthetic returns: a 12% total gain at the last point, followed by another 10% gain.
  const p = full(), last = p.history.at(-1);
  Object.assign(last, { twr: '0.10', twr_total: '0.12' });
  p.flows = [];
  assert.equal(sinceTotal(p, { dollars: true, total: Number(last.value) * 1.1 }).toFixed(6), '0.232000');
  p.dividends = [{ symbol: 'SPY', per_share: '1' }, { symbol: 'SPY', per_share: '2' }, { symbol: 'AAPL', per_share: '4' }];
  assert.equal(spyTotal(p), spySinceStatement(p) + 3 / Number(p.history[0].spy));
  p.quotes.items = p.quotes.items.filter(q => q.symbol !== 'SPY');
  assert.equal(spyTotal(p), null);
});

test('without a club total return both lines stay price only, even with per-share dividends', () => {
  const p = load('portfolio.public.json'), s = compute(p);
  p.dividends = [{ symbol: 'SPY', per_share: '1' }];
  assert.equal(sinceTotal(p, s), sinceStatement(p, s));
  assert.equal(spyTotal(p), spySinceStatement(p));
});

test('S&P 500 since the statement: SPY price now over its Sept 22 statement price, same in both payloads', () => {
  const p = full();
  const spy = Number(p.quotes.items.find(q => q.symbol === 'SPY').price);
  assert.equal(p.history[0].spy, '774.35');
  assert.equal(spySinceStatement(p).toFixed(6), (spy / 774.35 - 1).toFixed(6));
  assert.equal(spySinceStatement(load('portfolio.public.json')).toFixed(6), (spy / 774.35 - 1).toFixed(6));
  p.quotes.items = p.quotes.items.filter(q => q.symbol !== 'SPY');
  assert.equal(spySinceStatement(p), null);
});

test('comparison chart with no SPY position draws only the portfolio line', () => {
  const p = full();
  p.holdings = p.holdings.filter(h => h.symbol !== 'SPY');
  const series = comparisonSeries(p, compute(p));
  assert.equal(series.length, 1);
  assert.ok(series[0].points.every(pt => Number.isFinite(pt.y)));
});

test('since-Sept-22 chart: both lines start at 0 and end at the headline figures', () => {
  for (const f of ['portfolio.json', 'portfolio.public.json']) {
    const p = load(f), s = compute(p);
    const [club, spy] = sinceSeries(p, s);
    assert.equal(club.name, 'Club'); assert.equal(spy.name, 'S&P 500');
    assert.equal(club.points[0].y, 0); assert.equal(spy.points[0].y, 0);
    assert.equal(club.points.at(-1).y.toFixed(4), sinceStatement(p, s).toFixed(4));
    assert.equal(spy.points.at(-1).y.toFixed(4), spySinceStatement(p).toFixed(4));
  }
});

test('since-Sept-22 chart tolerates a payload without history or twr', () => {
  const p = full(), s = compute(p);
  assert.deepEqual(sinceSeries({ ...p, history: undefined }, s).map(x => x.points.length), [1]);   // one 0% point, so the chart still draws
  const noTwr = { ...p, history: p.history.map(({ twr, ...h }) => h) };
  assert.ok(sinceSeries(noTwr, s)[0].points.every(pt => Number.isFinite(pt.y)));
});

test('every page script parses (a stray quote once broke screens.html)', async () => {
  const { readdirSync, writeFileSync, mkdtempSync, rmSync } = await import('node:fs');
  const { execFileSync } = await import('node:child_process');
  const { tmpdir } = await import('node:os');
  const { join } = await import('node:path');
  const web = new URL('../web/', import.meta.url);
  const dir = mkdtempSync(join(tmpdir(), 'club-pages-'));
  try {
    const pages = readdirSync(web).filter(f => f.endsWith('.html'));
    assert.ok(pages.length >= 5);
    for (const page of pages) {
      const html = readFileSync(new URL(page, web), 'utf8');
      const scripts = [...html.matchAll(/<script(?![^>]*\bsrc=)[^>]*>([\s\S]*?)<\/script>/g)].map(m => m[1]);
      scripts.forEach((code, i) => {
        const f = join(dir, `${page}.${i}.mjs`);
        writeFileSync(f, code);
        try { execFileSync(process.execPath, ['--check', f], { stdio: 'pipe' }); }
        catch (e) { assert.fail(`${page} script ${i}: ${String(e.stderr).split('\n').find(l => /Error/.test(l))}`); }
      });
    }
  } finally { rmSync(dir, { recursive: true, force: true }); }
});

test('$100 story: club and SPY per $100 in whole cents, with a gap that matches the two values shown', () => {
  let h = hundredStory(-0.0454, -0.0188);
  assert.deepEqual([h.clubC, h.spyC, h.gapC, h.verdict], [9546, 9812, -266, 'behind']);
  assert.equal(hundredStory(-0.0188, -0.0454).verdict, 'ahead');
  assert.equal(hundredStory(0.00004, -0.00004).verdict, 'level');
  // independent rounding of the gap would give 1 cent here; the shown values differ by 2
  h = hundredStory(0.000051, -0.000051);
  assert.deepEqual([h.clubC, h.spyC, h.gapC], [10001, 9999, 2]);
  for (const bad of [null, NaN, Infinity]) { assert.equal(hundredStory(bad, 0.01), null); assert.equal(hundredStory(0.01, bad), null); }
  assert.notEqual(hundredStory(0, 0), null);
  // the scale is symmetric around $100, holds both points and grows in steps
  assert.deepEqual([h.lo, h.hi], [95, 105]);
  assert.deepEqual([hundredStory(-0.05, 0).lo, hundredStory(0.1, 0).lo, hundredStory(-0.3, 0.3).lo], [90, 80, 50]);
  // far moves: the scale grows to hold both values, never below $0, and unequal values never share a point
  h = hundredStory(-0.9, 0.9);
  assert.deepEqual([h.lo, h.hi], [0, 300]);
  assert.ok(Math.abs(h.clubPos - 10 / 300) < 1e-9 && Math.abs(h.spyPos - 190 / 300) < 1e-9 && Math.abs(h.midPos - 1 / 3) < 1e-9);
  for (const [c, sp] of [[3, 2], [-0.99, -0.8], [40, 0.01], [0.5, -0.5]]) {
    const x = hundredStory(c, sp);
    assert.ok(x.clubPos >= 0 && x.clubPos <= 1 && x.spyPos >= 0 && x.spyPos <= 1 && x.clubPos > x.spyPos === c > sp, `${c} vs ${sp}`);
    assert.ok(x.lo <= Math.min(x.clubC, x.spyC) / 100 && x.hi >= Math.max(x.clubC, x.spyC) / 100);
  }
  assert.equal(hundredStory(-0.0454, -0.0188).midPos, 0.5);
  // the scale follows whichever value is further from $100, and steps exactly at its thresholds
  h = hundredStory(0, 0.15);
  assert.deepEqual([h.lo, h.hi, h.spyPos], [80, 120, 0.875]);
  assert.deepEqual([hundredStory(0.04, 0).hi, hundredStory(0.0401, 0).hi], [105, 110]);
  h = hundredStory(-0.0454, -0.0188);
  assert.ok(h.clubPos > 0 && h.clubPos < h.spyPos && h.spyPos < 0.5);
});

test('$100 story: the full and public payloads tell the same story, and the slide says how dividends are counted', () => {
  const a = full(), b = load('portfolio.public.json');
  const ha = hundredStory(sinceStatement(a, compute(a)), spySinceStatement(a));
  const hb = hundredStory(sinceStatement(b, compute(b)), spySinceStatement(b));
  // The S&P 500 side is the same; the club side is the public payload's approximate return.
  assert.equal(ha.spyC, hb.spyC);
  assert.ok(Math.abs(ha.clubC - hb.clubC) < ROUNDING * 10000, `${ha.clubC} vs ${hb.clubC}`);
  assert.equal(ha.verdict, hb.verdict);
  assert.equal(ha.verdict, ha.gapC > 0 ? 'ahead' : ha.gapC < 0 ? 'behind' : 'level');
  const tv = readFileSync(new URL('../web/tv.html', import.meta.url), 'utf8');
  // Full payload: the club line includes dividends (history[].twr_total) and so does the S&P 500 line
  // (SPY price plus its dividends). Public payload: no dividend amounts, so both lines are price only.
  assert.match(tv, /dividends included/);
  assert.match(tv, /SPY price plus its dividends/);
  assert.match(tv, /price only \(no dividends\) for both the club and the S&amp;P 500/);
  assert.match(tv, /Past results do not predict future ones/);
});

test('cost basis walk: statement + bought - cost of shares sold = today, and the change is the reinvested gain', () => {
  const p = full(), s = compute(p), w = costBasisWalk(p);
  assert.equal(w.start, 100831.99);
  // totals known from the Nov 11 and Dec 9 trades, so a walk that ignores the trades fails here
  assert.equal(w.bought.toFixed(2), '14379.04');
  assert.equal(w.removed.toFixed(2), '15190.33');
  assert.equal(w.proceeds.toFixed(2), '13970.68');
  assert.equal(w.realized.toFixed(2), '-1219.65');
  assert.equal(w.end.toFixed(2), '100020.70');
  assert.equal(w.end.toFixed(2), s.cost.toFixed(2));
  assert.equal(w.change.toFixed(2), (w.realized - w.cashKept).toFixed(2));
  assert.equal(costBasisWalk(load('portfolio.public.json')), null);
});

test('cost basis story: each sentence is true for a gain, a loss, a buy with other money, a buy only and a sale only', () => {
  const mk = (bought, removed, proceeds) => ({ start: 1000, bought, removed, proceeds, realized: proceeds - removed,
    end: 1000 + bought - removed, change: bought - removed, cashKept: proceeds - bought });
  const text = (w, est) => costBasisStory(w, est).join(' ');
  // today's shape (Nov 11 SPY gain, then the Dec 9 RDDT and DOCN losses): a net loss, and the
  // buys cost more than the sales brought in
  let t = text(costBasisWalk(full()), true);
  assert.match(t, /realized loss is \$1,219\.65 \(estimated\)/);
  assert.match(t, /brought in \$13,970\.68 \(estimated\)/);
  assert.match(t, /cost basis fell by \$811\.29/);
  assert.match(t, /purchases cost \$408\.36 more than the sales brought in/);
  // the Nov 11 shape: gain, nearly all reinvested
  t = text({ ...mk(10641.22, 9783.48, 10658.34), realized: 874.86 }, true);
  assert.match(t, /realized gain is \$874\.86 \(estimated\)/);
  assert.match(t, /brought in \$10,658\.34 \(estimated\)/);
  assert.match(t, /cost basis rose by \$857\.74/);
  assert.match(t, /\$874\.86 minus the \$17\.12 not reinvested/);
  assert.match(t, /\$17\.12 of the sale proceeds was not reinvested/);
  assert.doesNotMatch(t, /more than the sales brought in/);
  // zero gain, all proceeds reinvested: nothing moved, and an estimate stays marked
  t = text(mk(500, 500, 500), true);
  assert.match(t, /no realized gain or loss \(estimated\)/);
  assert.match(t, /cost basis did not change\. All of the sale proceeds were reinvested\./);
  assert.doesNotMatch(t, /rose|fell/);
  // loss with the basis unchanged: the buy cost more than the sale brought in
  t = text(mk(500, 500, 400));
  assert.match(t, /realized loss is \$100\.00/);
  assert.match(t, /cost basis did not change\. The purchases cost \$100\.00 more/);
  // float residue is not a rise: 100.01 + 200.02 - 300.03 is 5.7e-14, not zero
  t = text({ start: 1000, bought: 100.01 + 200.02, removed: 300.03, proceeds: 400.03, realized: 100, end: 1000, change: 100.01 + 200.02 - 300.03, cashKept: 400.03 - 300.03 });
  assert.match(t, /did not change/);
  assert.doesNotMatch(t, /The rise/);
  // gain with every dollar reinvested
  t = text(mk(600, 500, 600));
  assert.match(t, /The rise is the realized gain, reinvested\. It is not money added by members\./);
  // sale only: the fall is the original cost, not the proceeds
  assert.match(text(mk(0, 500, 600)), /fell by \$500\.00: the original cost of the shares sold\./);
  // an estimated buy is marked whether or not something was sold; an exact buy is not
  assert.match(costBasisStory(mk(700, 500, 600), false, true).join(' '), /bought \$700\.00 \(estimated\)/);
  assert.doesNotMatch(text(mk(700, 500, 600)) + text(mk(500, 0, 0)), /estimated/);
  // an estimated buy is marked
  assert.match(costBasisStory(mk(500, 0, 0), false, true).join(' '), /bought \$500\.00 \(estimated\)/);
  // gain plus other money: the rise is not "the gain minus" anything
  t = text(mk(700, 500, 600));
  assert.match(t, /rose by \$200\.00/);
  assert.match(t, /cost \$100\.00 more than the sales brought in/);
  assert.doesNotMatch(t, /minus the \$|not money added/);
  // loss, fully reinvested
  t = text(mk(400, 500, 400));
  assert.match(t, /realized loss is \$100\.00/);
  assert.match(t, /fell by \$100\.00/);
  assert.doesNotMatch(t, /gain|rose|-\$|−/);
  // buy only
  t = text(mk(500, 0, 0));
  assert.match(t, /sold nothing, so the cost basis rose by \$500\.00/);
  assert.doesNotMatch(t, /realized|sale removes/);
  // sale only
  t = text(mk(0, 500, 600));
  assert.match(t, /Nothing was bought, so the cost basis fell by \$500\.00/);
  assert.doesNotMatch(t, /reinvest|rose/);
  // per-sale rounding that does not add up says so
  t = text({ ...mk(0, 33.33, 50.01), realized: 16.67 });
  assert.match(t, /rounded to the cent/);
});

test('trades page: the cost basis section needs dollar amounts on', () => {
  const src = readFileSync(new URL('../web/trades.html', import.meta.url), 'utf8');
  assert.match(src, /if \(dollars && ties && /);
});

test('since-Sept-22 chart with no history still yields a drawable Club line', () => {
  const p = full(), s = compute(p);
  const [club] = sinceSeries({ ...p, history: [] }, s);
  assert.equal(club.points.length, 1);
  assert.equal(club.points[0].y, 0);
});

test('since-Sept-22 chart omits unmeasured Club returns but keeps S&P history', () => {
  const p = full();
  const newest = Math.max(...p.quotes.items.map(q => Date.parse(q.provider_update_at_utc)));
  p.history = [
    { as_of_utc: new Date(newest - 86400000).toISOString(), spy: '100' },
    { as_of_utc: new Date(newest).toISOString(), spy: '110', twr: 'unavailable' },
  ];
  const [club, spy] = sinceSeries(p, compute(p));
  assert.deepEqual(club.points, []);
  assert.equal(spy.name, 'S&P 500');
  assert.deepEqual(spy.points.map(pt => pt.y), [0, 110 / 100 - 1]);
});

test('headlines: recent, complete, https, held, 2 per holding, 10 in all, newest first', () => {
  const now = Date.parse('2026-11-12T14:00:00Z');
  const hr = h => new Date(now - h * 3600e3).toISOString();
  const row = (symbol, link, h, title = `${symbol} ${link}`) => ({ symbol, title, link: `https://x.test/${link}`, published_utc: hr(h) });
  const doc = { checked_at_utc: hr(2), symbols_failed: ['AMD'], items: [
    row('MU', 'a', 5), row('MU', 'b', 3), row('MU', 'c', 1), row('CAT', 'd', 2), row('CAT', 'old', 24 * 8),
    { ...row('CAT', 'http', 1), link: 'http://x.test/http' }, row('ZZZ', 'z', 1), row('AAPL', 'dup', 4, 'MU b'),
    { ...row('AAPL', 'nodate', 1), published_utc: 'x' }, { ...row('AAPL', 'blank', 1), title: '  ' }] };
  const r = selectNews(doc, now, { held: new Set(['MU', 'CAT', 'AAPL']) });
  assert.deepEqual(r.items.map(i => i.link.slice(15)), ['c', 'd', 'b']);   // MU capped at 2 (a dropped); dup title dropped
  assert.equal(r.failed, 1);
  const many = { checked_at_utc: hr(1), items: 'ABCDEFGHIJKLMNO'.split('').map((s, n) => row(s, s, n + 1)) };
  assert.equal(selectNews(many, now).items.length, 10);
});

test('headlines: a check older than 3 days, or a broken file, gives null (the page says unavailable)', () => {
  const now = Date.parse('2026-11-12T14:00:00Z');
  const item = { symbol: 'MU', title: 't', link: 'https://x.test/a', published_utc: '2026-11-12T10:00:00Z' };
  assert.equal(selectNews({ checked_at_utc: '2026-11-09T13:00:00Z', items: [item] }, now), null);
  assert.notEqual(selectNews({ checked_at_utc: '2026-11-09T15:00:00Z', items: [item] }, now), null);
  for (const bad of [null, {}, { items: [] }, { checked_at_utc: 'x', items: [] }, { checked_at_utc: '2026-11-12T10:00:00Z' }]) assert.equal(selectNews(bad, now), null);
});

test('ticker: holdings and market headlines, newest first, deduplicated, stale files and tips left out', () => {
  const now = Date.parse('2026-12-09T22:00:00Z');
  const hr = h => new Date(now - h * 3600e3).toISOString();
  const hold = (symbol, link, h, title = `${symbol} ${link}`) => ({ symbol, title, link: `https://x.test/${link}`, published_utc: hr(h) });
  const mk = (topic, link, h, title = `${topic} ${link}`, source = 'Yahoo Finance') => ({ topic, label: topic.toUpperCase(), title, link: `https://m.test/${link}`, published_utc: hr(h), source });
  const holdings = { checked_at_utc: hr(1), items: [hold('NVDA', 'a', 1), hold('NVDA', 'b', 2), hold('MU', 'c', 3), hold('MU', 'tip', 0.5, '3 Stocks to Buy Now: MU'),
    hold('MU', 'pred', 0.6, 'Prediction: MU Will Be Worth More Than Apple'),
    hold('SOLD', 's', 1), hold('MU', 'old', 24 * 5)] };
  const market = { checked_at_utc: hr(1), items: [mk('fed', 'f1', 0.5), mk('fed', 'f2', 1.5), mk('fed', 'f3', 2.5), mk('fed', 'off', 0.2, 'Federal Reserve issues FOMC statement', 'Federal Reserve'),
    mk('oil', 'o1', 4, 'NVDA a'), { ...mk('oil', 'http', 1), link: 'http://m.test/x' }] };
  const r = tickerNews(holdings, market, now, { held: new Set(['NVDA', 'MU']) });
  assert.deepEqual(r.items.map(i => i.link.slice(15)), ['off', 'f1', 'a', 'f2', 'c']);   // 1 per holding, 2 per topic+source, dup title of 'a' dropped
  assert.deepEqual(r.items.map(i => i.kind), ['market', 'market', 'holding', 'market', 'holding']);
  assert.equal(r.items[2].tag, 'NVDA');
  assert.equal(r.items[0].tag, 'FED');
  assert.deepEqual(r.sources.sort(), ['Federal Reserve', 'Yahoo Finance']);
  // Either file alone still works; a stale or broken file adds nothing; nothing at all gives null.
  assert.equal(tickerNews(holdings, null, now, { held: new Set(['NVDA', 'MU']) }).items.length, 2);
  assert.equal(tickerNews({ ...holdings, checked_at_utc: hr(80) }, market, now).items.every(i => i.kind === 'market'), true);
  assert.equal(tickerNews(null, { items: 'x' }, now), null);
  assert.equal(tickerNews({ checked_at_utc: hr(80), items: [] }, { checked_at_utc: hr(1), items: [] }, now), null);
  // The TV keeps Yahoo off until open row O5 is decided: Fed items only, and no holding headlines.
  const fedOnly = tickerNews(holdings, market, now, { held: new Set(['NVDA', 'MU']), sources: new Set(['Federal Reserve']) });
  assert.deepEqual(fedOnly.items.map(i => i.title), ['Federal Reserve issues FOMC statement']);
  assert.deepEqual(fedOnly.sources, ['Federal Reserve']);
  // A short tape keeps the Fed's own release even when newer news stories would fill it.
  const olderFed = { ...market, items: market.items.map(i => (i.source === 'Federal Reserve' ? { ...i, published_utc: hr(3) } : i)) };
  assert.deepEqual(tickerNews(null, olderFed, now, { maxMarket: 1 }).items.map(i => i.source), ['Federal Reserve']);
  assert.equal(tickerNews(holdings, { ...market, items: market.items.filter(i => i.source !== 'Federal Reserve') }, now, { sources: new Set(['Federal Reserve']) }), null);
  // A buy/sell tip in the market file is left out too (the snapshot script normally removes it first).
  const tipped = { ...market, items: [mk('fed', 'tip', 0.1, '5 Stocks to Buy Before the Fed Meets'), ...market.items] };
  assert.equal(tickerNews(null, tipped, now).items.some(i => i.link.endsWith('/tip')), false);
});

test('ago: relative time in words', () => {
  const now = Date.parse('2026-11-12T14:00:00Z');
  const at2 = ms => ago(now - ms, now);
  assert.equal(at2(30e3), 'just now');
  assert.equal(at2(25 * 60e3), '25 minutes ago');
  assert.equal(at2(3600e3), '1 hour ago');
  assert.equal(at2(5 * 3600e3), '5 hours ago');
  assert.equal(at2(30 * 3600e3), 'yesterday');
  assert.equal(at2(4 * 86400e3), '4 days ago');
});

test('agoShort: a headline\'s age in a few letters (TV news slide)', () => {
  const now = Date.parse('2026-11-12T14:00:00Z');
  const at = ms => agoShort(now - ms, now);
  assert.equal(at(10e3), '1m');                 // never "0m"
  assert.equal(at(-60e3), '1m');                // a clock a little ahead never gives a negative age
  assert.equal(at(59 * 60e3), '59m');
  assert.equal(at(60 * 60e3), '1h');
  assert.equal(at(23.9 * 3600e3), '23h');       // whole hours, rounded down
  assert.equal(at(24 * 3600e3), '1d');
  assert.equal(at(4.5 * 86400e3), '4d');
});

test('selectNews preserves full teaser and renderer appends it as text', async () => {
  const { runInNewContext } = await import('node:vm');
  const { el } = await import('../web/core.js');
  const teaser = 'Full <img src=x onerror=alert(1)> & teaser.  Second sentence.';
  const now = Date.now();
  const item = { symbol: 'MU', title: 'Micron news', link: 'https://example.com/a', published_utc: new Date(now).toISOString(), teaser };
  const doc = { checked_at_utc: item.published_utc, items: [item, { ...item, title: 'Legacy headline', link: 'https://example.com/b', teaser: undefined }] };
  assert.equal(selectNews(doc, now).items[0].teaser, teaser);
  const node = tag => ({ tag, children: [], attrs: {}, append(kid) { this.children.push(kid); }, setAttribute(k, v) { this.attrs[k] = v; }, replaceChildren(...kids) { this.children = kids; } });
  const nodes = Object.fromEntries(['news', 'news-list', 'news-note'].map(id => [id, node('div')]));
  const oldDocument = globalThis.document;
  globalThis.document = { createElement: node };
  try {
    const html = readFileSync(new URL('../web/index.html', import.meta.url), 'utf8');
    const render = html.slice(html.indexOf('function renderNewsInner(s) {'), html.indexOf('\n}', html.indexOf('function renderNewsInner(s) {')) + 2);
    runInNewContext(render + '\nrenderNewsInner({ rows: [{symbol: "MU"}] });', {
      newsDoc: doc, selectNews, el, Date, URL, $: id => nodes[id], ago: () => 'now', fmtTime: () => 'now', fmtDay: () => 'today'
    });
    const [current, legacy] = nodes['news-list'].children;
    const rendered = current.children.find(n => n.className === 'teaser');
    assert.deepEqual(rendered.children, [teaser]);
    assert.equal(legacy.children.some(n => n.className === 'teaser'), false);
    assert.equal(current.children[1].attrs.href, item.link);
  } finally { globalThis.document = oldDocument; }
});

// ---------- Club vs S&P 500 race (raceData and friends) ----------
// Synthetic history: [as_of_utc, twr, spy price]. No summary, so no live point is added.
const racePayload = (rows, extra = {}) => ({
  statement: { date: '2026-09-22' }, calendar: full().calendar, trades: [],
  history: rows.map(([as_of_utc, twr, spy, kind = 'close']) => ({ date: as_of_utc.slice(0, 10), as_of_utc, twr: String(twr), spy: String(spy), kind })),
  quotes: { items: [{ symbol: 'SPY', price: String(rows.at(-1)[2]), previous_close: '1', provider_update_at_utc: rows.at(-1)[0] }] },
  ...extra,
});
const ms = iso => Date.parse(iso);

test('race: one point per ET date, the latest snapshot of that date, and the Sept 22 statement always kept as the base', () => {
  const D = raceData(racePayload([
    ['2026-09-22T13:45:00Z', 0, 100],
    ['2026-09-22T20:05:00Z', 0.01, 101],      // same ET date as the statement: kept beside it, never in its place
    ['2026-11-02T21:00:00Z', 0.02, 102],
    ['2026-11-03T01:30:00Z', 0.03, 103],      // 8:30 PM ET on Nov 2: the same ET date, later, so it wins
    ['2026-11-03T20:00:00Z', 0.04, 104],
    ['2026-11-03T21:03:00Z', 0.05, 105],
    ['2026-11-03T21:03:00Z', 0.05, 105],      // exact duplicate
  ]), null, ms('2026-11-04T15:00:00Z'));
  assert.deepEqual(D.pts.map(p => p.ymd), ['2026-09-22', '2026-09-22', '2026-11-02', '2026-11-03']);
  assert.equal(D.pts[0].t, ms('2026-09-22T13:45:00Z'));
  assert.equal(D.pts[0].status, 'statement');
  assert.equal(D.pts[2].club, 0.03);
  assert.equal(D.pts[3].t, ms('2026-11-03T21:03:00Z'));
  // The real payload: after the base, every ET date appears once and the first point is the statement.
  const p = full(), R = raceData(p, compute(p), ms(p.history.at(-1).as_of_utc) + 3600e3);
  assert.equal(R.pts[0].t, ms(p.history[0].as_of_utc));
  assert.equal(R.pts[0].status, 'statement');
  const days = R.pts.slice(1).map(x => x.ymd);
  assert.equal(new Set(days).size, days.length);
  assert.ok(R.pts.length < p.history.length, 'the saved history has duplicate dates to collapse');
});

test('race: every gap is Club minus S&P 500 from cumulative values, never a sum of daily differences', () => {
  // Club +10% twice (cumulative +21%), S&P flat: the gap is 21 pts, not 10 + 10.
  const D = raceData(racePayload([['2026-09-22T13:45:00Z', 0, 100], ['2026-11-02T21:00:00Z', 0.10, 100], ['2026-11-03T21:00:00Z', 0.21, 100]]), null, ms('2026-11-04T15:00:00Z'));
  const W = raceWindow(D, 0);
  assert.equal(W.end.g.toFixed(6), '21.000000');
  // The real payload: the end gap is the twr and SPY price return of the newest point, and it matches
  // the headline figures (sinceStatement, spySinceStatement) to 0.05 pts.
  const p = full(), s = compute(p), R = raceWindow(raceData(p, s, ms(p.history.at(-1).as_of_utc) + 3600e3), 0);
  const last = p.history.at(-1), spy0 = Number(p.history[0].spy);
  if (!R.end.live) assert.equal(R.end.g.toFixed(9), ((Number(last.twr) - (Number(last.spy) / spy0 - 1)) * 100).toFixed(9));
  assert.ok(Math.abs(R.end.g - (sinceStatement(p, s) - spySinceStatement(p)) * 100) < 0.05);
  assert.equal(gapText(R.end.g), gapText((sinceStatement(p, s) - spySinceStatement(p)) * 100));
});

test('race: the trend line names the widest gap since the start and its date', () => {
  // twr 0, S&P +1%, +5.4% (Nov 25), +3.7%: gaps -1, -5.4, -3.7.
  const rows = [['2026-09-22T13:45:00Z', 0, 100], ['2026-11-24T21:00:00Z', 0, 101], ['2026-11-25T21:00:00Z', 0, 105.4], ['2026-11-27T18:05:00Z', 0, 103.7]];
  const trend = r => gapTrend(raceWindow(raceData(racePayload(r), null, ms('2026-11-28T15:00:00Z')), 0));
  assert.deepEqual(trend(rows), { index: 2, text: 'narrowed from 5.4 on Nov 25' });
  assert.equal(trend(rows.slice(0, 3)).text, 'widest so far');
  // The club pulls ahead: the old extreme was on the other side.
  assert.equal(trend([...rows.slice(0, 3), ['2026-11-27T18:05:00Z', 0.03, 100]]).text, 'was 5.4 behind on Nov 25');
  assert.equal(trend([rows[0], ['2026-11-24T21:00:00Z', 0, 100.03]]), null);   // never more than 0.05 apart
});

test('race: the end point says "today so far" only while that session is open, from as_of_utc and the calendar, never kind', () => {
  const cal = full().calendar;
  const st = (t, now) => snapshotStatus(ms(t), cal, ms(now));
  assert.equal(st('2026-12-01T18:17:12Z', '2026-12-01T18:22:00Z'), 'today so far');
  assert.equal(st('2026-12-01T18:17:12Z', '2026-12-01T21:30:00Z'), 'during trading');    // after the close
  assert.equal(st('2026-12-01T18:17:12Z', '2026-12-02T14:00:00Z'), 'during trading');    // next morning
  assert.equal(st('2026-12-01T21:00:02Z', '2026-12-01T18:00:00Z'), 'close');
  assert.equal(st('2026-11-27T18:02:44Z', '2026-11-27T18:05:00Z'), 'close');             // after the 1:00 PM early close
  assert.equal(st('2026-11-27T17:30:00Z', '2026-11-27T17:45:00Z'), 'today so far');
  assert.equal(st('2026-11-27T17:30:00Z', '2026-11-27T18:30:00Z'), 'during trading');
  assert.equal(st('2026-09-29T23:59:51Z', '2026-09-30T15:00:00Z'), 'after hours');
  assert.equal(st('2026-11-26T18:00:00Z', '2026-11-26T18:05:00Z'), 'market closed');     // Thanksgiving
  assert.equal(st('2026-12-02T13:00:00Z', '2026-12-02T13:10:00Z'), 'before the open');   // 8:00 AM ET, that day still running
  assert.equal(st('2026-12-02T13:00:00Z', '2026-12-02T22:00:00Z'), 'before the open');
  assert.equal(pointWhen(raceWindow(raceData(racePayload([['2026-09-22T13:45:00Z', 0, 100], ['2026-12-02T13:00:00Z', -0.08, 96]]), null, ms('2026-12-02T13:10:00Z')), 0).end),
    'Dec 2, 8:00 AM (before the open)');
  const rows = [['2026-09-22T13:45:00Z', 0, 100], ['2026-12-01T18:17:12Z', -0.08, 96, 'close']];   // kind says close; it is not
  const end = now => raceWindow(raceData(racePayload(rows), null, ms(now)), 0).end;
  assert.equal(pointWhen(end('2026-12-01T18:22:00Z')), 'today so far, 1:17 PM');
  assert.equal(pointWhen(end('2026-12-01T18:22:00Z'), { et: true }), 'today so far, 1:17 PM ET');
  assert.equal(pointWhen(end('2026-12-01T21:30:00Z')), 'Dec 1, 1:17 PM (before the close)');
  assert.equal(pointWhen(raceWindow(raceData(racePayload([rows[0], ['2026-12-01T21:00:02Z', -0.08, 96, 'intraday']]), null, ms('2026-12-01T22:00:00Z')), 0).end), 'Dec 1 close');
  // The pages redraw the race when this key changes; with the same data it changes as the clock passes the close.
  const key = now => raceStatusKey(raceData(racePayload(rows), null, ms(now)));
  assert.notEqual(key('2026-12-01T20:59:00Z'), key('2026-12-01T21:00:00Z'));
  assert.equal(key('2026-12-01T18:22:00Z'), key('2026-12-01T20:59:00Z'));
  assert.equal(key('2026-12-01T21:00:00Z'), 'statement|during trading');
});

test('race: the trade marker is built from the recorded rows, grouped by trade date, with (est.) only for estimated rows', () => {
  const nov11 = p => (p.trades || []).filter(t => t.trade_date === '2026-11-11');
  const [ev] = tradeEvents(nov11(full()));
  assert.equal(ev.text, 'Nov 11 · reallocation: sold 14 SPY (est.), bought MU + CAT');
  assert.equal(ev.estimated, true);
  assert.equal(ev.t, ms('2026-11-11T17:54:00Z'));
  assert.equal(tradeEvents(nov11(load('portfolio.public.json')))[0].text, 'Nov 11 · reallocation: sold SPY (est.), bought MU + CAT');   // no share counts in public
  assert.equal(ev.short, 'Nov 11 · reallocation: sold SPY (est.), bought MU + CAT');   // the narrow-screen form keeps the word
  const filled = nov11(full()).map(t => ({ ...t, estimated: false }));
  assert.equal(tradeEvents(filled)[0].text, 'Nov 11 · reallocation: sold 14 SPY, bought MU + CAT');
  const more = [...filled, { type: 'buy', symbol: 'AAPL', trade_date: '2026-11-20', executed_at_utc: '2026-11-20T15:00:00Z', estimated: true }];
  assert.deepEqual(tradeEvents(more).map(e => e.text), ['Nov 11 · reallocation: sold 14 SPY, bought MU + CAT', 'Nov 20 · bought AAPL (est.)']);
  assert.deepEqual(tradeEvents([]), []);
  // A window starting after the trade does not show its marker.
  const D = raceData(racePayload([['2026-09-22T13:45:00Z', 0, 100], ['2026-11-10T21:00:00Z', 0, 100], ['2026-11-12T21:00:00Z', 0, 100], ['2026-11-13T21:00:00Z', 0, 100]], { trades: nov11(full()) }), null, ms('2026-11-14T15:00:00Z'));
  assert.equal(raceWindow(D, 0).events.length, 1);
  assert.equal(raceWindow(D, 2).events.length, 0);
});

test('race: "This week" starts at the last saved close before the week, and rebasing is chain-linked', () => {
  const rows = [['2026-09-22T13:45:00Z', 0, 100], ['2026-11-20T21:04:09Z', -0.16, 89], ['2026-11-25T21:02:38Z', -0.13, 92.5],
    ['2026-11-27T18:02:44Z', -0.10, 94], ['2026-11-30T21:00:02Z', -0.09, 94.5], ['2026-12-01T21:00:02Z', -0.08, 95.4]];
  const D = raceData(racePayload(rows), null, ms('2026-12-01T22:00:00Z'));
  const wk = weekBase(D);
  assert.deepEqual(wk, { index: 3, nominal: '2026-11-27' });
  const W = raceWindow(D, wk.index);
  assert.equal(W.base.ymd, '2026-11-27');
  assert.equal(W.pts[0].c, 0); assert.equal(W.pts[0].s, 0);
  assert.equal(W.end.c.toFixed(9), ((1 - 0.08) / (1 - 0.10) - 1).toFixed(9));     // not -0.08 - -0.10
  assert.equal(W.end.s.toFixed(9), (95.4 / 94 - 1).toFixed(9));
  assert.equal(W.end.g.toFixed(9), (((1 - 0.08) / (1 - 0.10) - 1 - (95.4 / 94 - 1)) * 100).toFixed(9));
  // No close saved on Nov 27 (only a mid-session point): the nearest earlier close, within 3 trading days.
  const noClose = rows.map(r => (r[0].startsWith('2026-11-27') ? ['2026-11-27T16:30:00Z', r[1], r[2]] : r));
  const D2 = raceData(racePayload(noClose), null, ms('2026-12-01T22:00:00Z'));
  assert.equal(D2.pts[weekBase(D2).index].ymd, '2026-11-25');
  // Nearest earlier close more than 3 trading days back: no chip.
  assert.equal(weekBase(raceData(racePayload([rows[0], ['2026-11-18T21:00:00Z', -0.1, 90], ...rows.slice(4)]), null, ms('2026-12-01T22:00:00Z'))), null);
});

test('race: a live point uses the headline figures and replaces the saved point of the same ET date', () => {
  const p = full(), last = p.history.at(-1);
  const t = new Date(ms(last.as_of_utc) + 5 * 60000).toISOString();
  p.quotes.items = p.quotes.items.map(q => ({ ...q, provider_update_at_utc: t }));
  const s = compute(p), D = raceData(p, s, ms(t));
  const before = raceData(full(), compute(full()), ms(t));
  const end = D.pts.at(-1);
  assert.equal(end.live, true);
  assert.equal(end.club.toFixed(9), sinceStatement(p, s).toFixed(9));
  assert.equal(end.spy.toFixed(9), spySinceStatement(p).toFixed(9));
  if (etDate(t) === before.pts.at(-1).ymd) assert.equal(D.pts.length, before.pts.length);
});
const etDate = iso => new Intl.DateTimeFormat('en-CA', { timeZone: 'America/New_York' }).format(new Date(iso));

test('race: dotted stretches are drawn shorter, everything else in calendar time', () => {
  const D = raceData(racePayload([['2026-09-22T13:45:00Z', 0, 100], ['2026-10-26T20:00:00Z', 0, 100], ['2026-10-27T20:00:00Z', 0, 100], ['2026-11-26T20:00:00Z', 0, 100]]), null, ms('2026-12-01T15:00:00Z'));
  assert.deepEqual(D.gaps.map(g => !!g), [true, false, true]);
  const cal = raceXScale(D.pts, D.gaps, 0, 1000, 1), squeezed = raceXScale(D.pts, D.gaps, 0, 1000, 0.4);
  const span = (f, i) => f(D.pts[i + 1].t) - f(D.pts[i].t);
  const day = 864e5;
  assert.ok(Math.abs(span(cal, 0) / span(cal, 1) - (D.pts[1].t - D.pts[0].t) / day) < 1e-6);   // plain calendar time
  const r = span(squeezed, 0) / span(squeezed, 1);
  assert.ok(Math.abs(r - 0.4 * (D.pts[1].t - D.pts[0].t) / day) < 1e-6);                    // the gap at 40% of its length
  assert.equal(squeezed(D.pts[0].t), 0); assert.equal(squeezed(D.pts.at(-1).t), 1000);
  let prev = -1;
  for (let t = D.pts[0].t; t <= D.pts.at(-1).t; t += 6 * 3600e3) { const v = squeezed(t); assert.ok(v >= prev); prev = v; }
});

test('race: formatting and payloads without history or twr', () => {
  assert.equal(pct1(-0.08334), '−8.3%'); assert.equal(pct1(0.0004), '0.0%'); assert.equal(pct1(0.029), '+2.9%');
  assert.equal(gapText(-3.695), '3.7 pts behind'); assert.equal(gapText(0.05), 'even'); assert.equal(gapText(1.47), '1.5 pts ahead');
  const p = full(), s = compute(p);
  assert.equal(raceData({ ...p, history: undefined }, s).pts.length, 0);
  // Payloads from before twr was recorded: no saved point can be compared, so the pages show
  // "Not enough saved prices yet to compare." (the old chart drew only the live point for them too).
  const noTwr = { ...p, history: p.history.map(({ twr, ...h }) => h) };
  assert.equal(raceData(noTwr, null).pts.length, 0);
  assert.ok(raceData(noTwr, s).pts.length < 2);
});

test('race: a saved row with no SPY price or no twr is left out, never plotted as -100% or 0%', t => {
  const p = full(), s = compute(p), when = ms(p.history.at(-1).as_of_utc) + 3600e3;
  const good = raceData(p, s, when);
  const k = p.history.findIndex(h => h.as_of_utc.startsWith('2026-11-11'));
  if (k < 0) return t.skip(NO_INPUTS + 'no 2026-11-11 point in the saved history');
  assert.ok(k > 0);
  for (const field of ['spy', 'twr']) {
    const bad = { ...p, history: p.history.map((h, i) => (i === k ? { ...h, [field]: null } : h)) };
    const D = raceData(bad, s, when);
    assert.ok(D.pts.every(x => x.spy > -0.5 && Number.isFinite(x.club)), field);
    const sameDay = p.history.filter(h => etDate(h.as_of_utc) === etDate(p.history[k].as_of_utc)).length;
    if (sameDay === 1) {
      assert.equal(D.pts.length, good.pts.length - 1, field);
      assert.deepEqual(D.partial, [etDate(p.history[k].as_of_utc)], field);   // its dotted stretch says "incomplete"
    }
    assert.equal(gapTrend(raceWindow(D, 0)).text, gapTrend(raceWindow(good, 0)).text, field);
  }
  // Synthetic: the base itself has no SPY price, so nothing can be compared.
  const rows = [['2026-09-22T13:45:00Z', 0, 100], ['2026-11-02T21:00:00Z', 0.1, 101], ['2026-11-03T21:00:00Z', 0.2, 102]];
  const nulled = racePayload(rows); nulled.history[1].spy = null;
  const D = raceData(nulled, null, ms('2026-11-04T15:00:00Z'));
  assert.deepEqual(D.pts.map(x => x.ymd), ['2026-09-22', '2026-11-03']);
  assert.deepEqual(D.partial, ['2026-11-02']);
  assert.deepEqual(good.partial, []);
});

// ---------- Club vs S&P 500 by calendar month (monthData) ----------
const monthsOf = (rows, now) => monthData(raceData(racePayload(rows), null, ms(now)), { nowMs: ms(now), maxMonths: 12 });
// Statement Sept 22, an after-hours point Sept 29 (no Sept 30 price), the Oct 30 close, the Nov 30 close, Dec 1 close.
const MONTH_ROWS = [['2026-09-22T13:45:00Z', 0, 100], ['2026-09-29T23:59:51Z', -0.02075, 98.689], ['2026-10-15T20:02:00Z', -0.05, 97],
  ['2026-10-30T20:03:23Z', -0.0603, 97.6], ['2026-11-13T21:02:26Z', -0.07, 95], ['2026-11-30T21:00:02Z', -0.0991547, 94.49],
  ['2026-12-01T21:00:02Z', -0.0817862, 95.43]];

test('months: chained month returns equal the all-saved-history return exactly, in the real payload and in synthetic data', () => {
  const p = full(), s = compute(p), now = ms(p.history.at(-1).as_of_utc) + 3600e3;
  const evening = [...MONTH_ROWS.slice(0, 6), ['2026-11-30T22:30:00Z', -0.098, 94.6]];   // after the month's last close
  for (const [q, D] of [[p, raceData(p, s, now)], ...[[MONTH_ROWS, '2026-12-02T04:00:00Z'], [evening, '2026-12-01T01:00:00Z']]
    .map(([rows, at]) => [racePayload(rows), raceData(racePayload(rows), null, ms(at))])]) {
    const M = monthData(D, { nowMs: now, maxMonths: 2 });
    // A finished month ends at its last session's close, also when a later after-hours price is saved.
    const newest = D.pts.at(-1), [y, m] = newest.ymd.split('-').map(Number);
    const monthEnd = prevTradingDay(new Date(Date.UTC(y, m, 1)).toISOString().slice(0, 10), p.calendar.weekday_holidays);
    const end = (newest.ymd === monthEnd && D.closes.get(monthEnd)) || newest;
    const W = raceWindow({ ...D, pts: [D.pts[0], end] }, 0);
    assert.ok(M.all.length >= 3);
    assert.ok(M.rows.length <= 2, 'the display cap does not change the total');
    const chain = k => M.all.reduce((a, r) => a * (1 + r[k]), 1) - 1;
    assert.ok(Math.abs(chain('c') - W.end.c) < 1e-12, `club ${chain('c')} vs ${W.end.c}`);
    assert.ok(Math.abs(chain('s') - W.end.s) < 1e-12, `spy ${chain('s')} vs ${W.end.s}`);
    assert.ok(Math.abs(M.total.c - W.end.c) < 1e-12 && Math.abs(M.total.s - W.end.s) < 1e-12);
    assert.ok(Math.abs(M.total.g - W.end.g) < 1e-9);
    // Each month starts at the very point the one before it ends on; the first starts at the statement.
    assert.equal(M.all[0].base, D.pts[0]);
    M.all.slice(1).forEach((r, k) => assert.equal(r.base, M.all[k].end));
    assert.equal(M.all.at(-1).end, end);
    // Against the raw history too, so a bug in the per-date dedupe cannot hide in both sides.
    const h0 = q.history[0], h1 = q.history.find(h => ms(h.as_of_utc) === end.t) ?? q.history.at(-1);
    assert.ok(Math.abs(M.total.c - ((1 + Number(h1.twr)) / (1 + Number(h0.twr)) - 1)) < 1e-12);
    assert.ok(Math.abs(M.total.s - (Number(h1.spy) / Number(h0.spy) - 1)) < 1e-12);
  }
});

test('months: one month = (1 + twr_end) / (1 + twr_base) - 1 and SPY price ratio, from the prior month-end close', () => {
  const M = monthsOf(MONTH_ROWS, '2026-12-02T04:00:00Z');
  const nov = M.all.find(r => r.m === '2026-11');
  assert.equal(nov.base.ymd, '2026-10-30'); assert.equal(nov.end.ymd, '2026-11-30');
  assert.equal(nov.c.toFixed(12), ((1 - 0.0991547) / (1 - 0.0603) - 1).toFixed(12));
  assert.equal(nov.s.toFixed(12), (94.49 / 97.6 - 1).toFixed(12));
  assert.equal(nov.mark, ''); assert.equal(nov.soFar, false); assert.deepEqual(nov.notes, []);
});

test('months: the first month is partial and marked *, from the first saved statement', () => {
  const M = monthsOf(MONTH_ROWS, '2026-12-02T04:00:00Z');
  const sep = M.all[0];
  assert.equal(sep.m, '2026-09');
  assert.equal(sep.partial, true);
  assert.ok(sep.mark.startsWith('*'));
  assert.equal(sep.base.status, 'statement');
  assert.ok(M.all.slice(1).every(r => !r.partial && !r.mark.includes('*')));
  assert.match(sep.notes[0], /^Partial month: starts at the Sept 22 statement/);
});

test('months: no saved close on a month-end session uses the latest saved point on or before the month end, marked †', () => {
  const M = monthsOf(MONTH_ROWS, '2026-12-02T04:00:00Z');
  const [sep, oct, nov] = M.all;
  // Sept 30 has no saved price: Sept ends, and Oct starts, at the Sept 29 after-hours point.
  assert.equal(sep.end.ymd, '2026-09-29'); assert.equal(sep.end.status, 'after hours');
  assert.equal(sep.mark, '*†'); assert.equal(oct.mark, '†');
  assert.equal(oct.base.ymd, '2026-09-29');
  assert.match(sep.notes.join(' '), /Ends at Sept 29, 7:59 PM \(after hours\): no closing price saved for Sept 30\./);
  assert.match(oct.notes.join(' '), /Starts at Sept 29, 7:59 PM \(after hours\): no closing price saved for Sept 30\./);
  assert.equal(nov.mark, '');
  // A month whose last session has only a mid-session price: that price, marked; never a "so far" month once it is over.
  const midDay = MONTH_ROWS.map(r => (r[0].startsWith('2026-11-30') ? ['2026-11-30T17:00:00Z', r[1], r[2]] : r));
  const N = monthsOf(midDay, '2026-12-02T04:00:00Z').all.find(r => r.m === '2026-11');
  assert.equal(N.end.status, 'during trading'); assert.equal(N.mark, '†'); assert.equal(N.soFar, false);
  // Nothing saved on the last session at all: the latest earlier point (Nov 13 close).
  const gone = monthsOf(MONTH_ROWS.filter(r => !r[0].startsWith('2026-11-30')), '2026-12-02T04:00:00Z');
  const nov2 = gone.all.find(r => r.m === '2026-11'), dec2 = gone.all.find(r => r.m === '2026-12');
  assert.equal(nov2.end.ymd, '2026-11-13'); assert.equal(nov2.mark, '†'); assert.equal(dec2.mark, '†');
  // The last month, once over, with no month-end close: marked, not "so far".
  const over = monthsOf(MONTH_ROWS.slice(0, 5), '2026-12-02T04:00:00Z').all.at(-1);
  assert.equal(over.m, '2026-11'); assert.equal(over.soFar, false); assert.equal(over.mark, '†');
});

test('months: the headline is the last full month until the current month has 10 sessions with saved prices', () => {
  assert.equal(HEADLINE_MIN_SESSIONS, 10);
  const base = MONTH_ROWS.slice(0, 6);   // through the Nov 30 close
  // December sessions: Dec 1-4, 7-11, 14 (ten sessions), each with a saved close at 4:00 PM ET.
  const decDays = ['01', '02', '03', '04', '07', '08', '09', '10', '11', '14'];
  const dec = decDays.map((d, i) => [`2026-12-${d}T21:00:02Z`, -0.09 + i * 0.001, 95 + i * 0.1]);
  const at = n => monthsOf([...base, ...dec.slice(0, n)], `2026-12-${decDays[n - 1]}T22:00:00Z`);
  const M9 = at(9);
  assert.equal(M9.all.at(-1).savedSessions, 9);
  assert.equal(M9.head.m, '2026-11');
  assert.equal(M9.other.m, '2026-12');
  assert.equal(monthLead(M9.other), 'December so far (9 trading days)');
  assert.match(monthHeadline(M9.head), /^November: \d+\.\d pts (behind|ahead of) the S&P 500$|^November: even with the S&P 500$/);
  const M10 = at(10);
  assert.equal(M10.all.at(-1).savedSessions, 10);
  assert.equal(M10.head.m, '2026-12');
  assert.equal(M10.head.soFar, true);
  assert.equal(M10.other.m, '2026-11');
  assert.match(monthHeadline(M10.head), /^December so far: /);
  // One trading day in: last full month leads, the month so far is the second line.
  const M1 = at(1);
  assert.equal(M1.head.m, '2026-11'); assert.equal(monthLead(M1.other), 'December so far (1 trading day)');
  // Sessions missing a saved price do not count: ten sessions elapsed, only eight saved.
  const holes = monthsOf([...base, ...dec.filter((_, i) => i !== 3 && i !== 6)], '2026-12-14T22:00:00Z');
  assert.equal(holes.all.at(-1).savedSessions, 8); assert.equal(holes.all.at(-1).sessions, 10);
  assert.equal(holes.head.m, '2026-11');
});

test('months: verdict words, and an ET month boundary (9 PM ET Nov 30 is November, not December)', () => {
  assert.equal(monthVerdict(-0.947), '0.9 pts behind the S&P 500');
  assert.equal(monthVerdict(0.932), '0.9 pts ahead of the S&P 500');
  assert.equal(monthVerdict(0.04), 'even with the S&P 500');
  assert.equal(monthVerdict(-0.049), 'even with the S&P 500');
  // 2026-12-01T02:00:00Z is 9:00 PM ET on Nov 30: an after-hours November point, so November ends there (marked †)
  // and there is no December yet.
  const rows = [...MONTH_ROWS.slice(0, 5), ['2026-12-01T02:00:00Z', -0.09, 94.4]];
  const M = monthsOf(rows, '2026-12-01T03:00:00Z');
  assert.deepEqual(M.all.map(r => r.m), ['2026-09', '2026-10', '2026-11']);
  const nov = M.all.at(-1);
  assert.equal(nov.end.ymd, '2026-11-30'); assert.equal(nov.end.status, 'after hours');
  // 01:00Z Dec 1 is 8:00 PM ET Nov 30, also November.
  const M2 = monthsOf([...MONTH_ROWS.slice(0, 5), ['2026-12-01T01:00:00Z', -0.09, 94.4]], '2026-12-01T03:00:00Z');
  assert.equal(M2.all.at(-1).m, '2026-11');
  // 05:00Z Dec 1 is midnight ET: December.
  const M3 = monthsOf([...MONTH_ROWS.slice(0, 6), ['2026-12-01T05:00:00Z', -0.09, 94.4]], '2026-12-01T06:00:00Z');
  assert.equal(M3.all.at(-1).m, '2026-12');
});

test('months: too little data gives null, and the display keeps at most the last 6 months', () => {
  assert.equal(monthsOf([['2026-09-22T13:45:00Z', 0, 100]], '2026-09-23T00:00:00Z'), null);
  const rows = [['2026-01-02T15:00:00Z', 0, 100]];
  for (let m = 1; m <= 11; m++) rows.push([`2026-${String(m).padStart(2, '0')}-15T20:30:00Z`, m / 100, 100 + m]);
  const M = monthData(raceData(racePayload(rows), null, ms('2026-11-20T00:00:00Z')));
  assert.equal(M.all.length, 11);
  assert.equal(M.rows.length, 6);
  assert.deepEqual(M.rows.map(r => r.m), ['2026-06', '2026-07', '2026-08', '2026-09', '2026-10', '2026-11']);
});

test('months: a saved close is used even when a later after-hours or weekend row on the same date wins the race dedupe', () => {
  // Nov 30 has the 4:00 PM close and an 11:59 PM row; the race keeps the later one, the bars the close.
  const late = [...MONTH_ROWS.slice(0, 6), ['2026-12-01T04:59:00Z', -0.1, 94.3], MONTH_ROWS[6]];
  const M = monthsOf(late, '2026-12-02T04:00:00Z');
  const nov = M.all.find(r => r.m === '2026-11'), dec = M.all.find(r => r.m === '2026-12');
  assert.equal(nov.end.status, 'close'); assert.equal(nov.end.ymd, '2026-11-30'); assert.equal(nov.mark, '');
  assert.equal(nov.c.toFixed(12), ((1 - 0.0991547) / (1 - 0.0603) - 1).toFixed(12));
  assert.equal(dec.base, nov.end); assert.equal(dec.mark, '');
  // A Saturday row after the Friday Oct 30 close: October still ends at the close.
  const sat = [...MONTH_ROWS.slice(0, 4), ['2026-10-31T16:00:00Z', -0.0603, 97.6], ...MONTH_ROWS.slice(4)];
  const oct = monthsOf(sat, '2026-12-02T04:00:00Z').all.find(r => r.m === '2026-10');
  assert.equal(oct.end.status, 'close'); assert.equal(oct.end.ymd, '2026-10-30'); assert.equal(oct.mark, '†');   // † only from its Sept 29 base
  assert.ok(!oct.notes.some(n => n.startsWith('Ends at')));
  // Still exact against the raw rows.
  const T = monthsOf(late, '2026-12-02T04:00:00Z').total;
  assert.ok(Math.abs(T.c - ((1 - 0.0817862) - 1)) < 1e-12 && Math.abs(T.s - (95.43 / 100 - 1)) < 1e-12);
});

test('months: a live quote is not a session with saved prices', () => {
  const p = full(), s = compute(p), last = p.history.at(-1).as_of_utc;
  const now = ms(last) + 2 * 864e5;
  const saved = monthData(raceData(p, s, now), { nowMs: now });
  const live = { ...p, quotes: { ...p.quotes, items: p.quotes.items.map(q => ({ ...q, provider_update_at_utc: new Date(now - 3600e3).toISOString() })) } };
  const D = raceData(live, s, now);
  assert.ok(D.pts.at(-1).live, 'the payload got a live point');
  const M = monthData(D, { nowMs: now });
  // Over all months: a live quote on the 1st starts a month of its own.
  const sessions = m => m.all.reduce((n, r) => n + r.savedSessions, 0);
  assert.equal(sessions(M), sessions(saved));
});

test('months: the first bar never covers more than its month, and a statement on a month-end close starts a full month', () => {
  // Statement Sept 22, next point Oct 15: Sept is a 0% partial bar, October starts at the statement (†).
  const M = monthsOf([['2026-09-22T13:45:00Z', 0, 100], ['2026-10-15T20:02:00Z', -0.05, 97], ['2026-10-30T20:03:23Z', -0.06, 97.6]], '2026-11-02T15:00:00Z');
  assert.deepEqual(M.all.map(r => `${r.short}${r.mark}`), ['Sept*†', 'Oct†']);
  assert.equal(M.all[0].c, 0); assert.equal(M.all[1].partial, false);
  assert.equal(M.all[1].base.status, 'statement');
  // Statement on the Sept 30 close: no Sept bar, October is a full month.
  const F = monthData(raceData(racePayload([['2026-09-30T20:01:00Z', 0, 100], ['2026-10-15T20:02:00Z', -0.05, 97], ['2026-10-30T20:03:23Z', -0.06, 97.6]],
    { statement: { date: '2026-09-30' } }), null, ms('2026-11-02T15:00:00Z')), { nowMs: ms('2026-11-02T15:00:00Z') });
  assert.deepEqual(F.all.map(r => `${r.short}${r.mark}`), ['Oct']);
  assert.equal(F.all[0].partial, false); assert.equal(F.all[0].sessions, 22);
  // The partial first month counts sessions from the statement, not from the 1st.
  const P = monthsOf(MONTH_ROWS, '2026-12-02T04:00:00Z').all[0];
  assert.equal(P.sessions, 5);   // Sept 23-29
});

test('months: a month with no saved prices folds into the next bar, which says so in its label', () => {
  const rows = [...MONTH_ROWS.slice(0, 4), MONTH_ROWS[6]];   // Oct 30 close, then Dec 1: nothing in November
  const M = monthsOf(rows, '2026-12-02T04:00:00Z');
  const last = M.all.at(-1);
  assert.equal(last.short, 'Nov–Dec'); assert.equal(last.full, 'November–December');
  assert.equal(last.base.ymd, '2026-10-30'); assert.equal(last.mark, '');   // an exact Oct 30 close: the range label, not †, says what it covers
  assert.equal(last.sessions, 21);   // Nov 2 to Dec 1, counted from the base
  assert.match(last.notes.join(' '), /No prices saved in November: this bar covers November through December\./);
});

test('months: one "even" rule in the verdict, the headline and the gap row', () => {
  for (const g of [0.05, -0.05, 0.049, 0.0501]) {
    const even = gapText(g) === 'even';
    assert.equal(monthVerdict(g) === 'even with the S&P 500', even, String(g));
    assert.equal(gapSigned(g) === '0.0', even, String(g));
  }
  assert.equal(gapSigned(0.0501), '+0.1'); assert.equal(gapSigned(-1.26), '−1.3');
});

test('months: spoken month names carry words, not * or †', () => {
  const M = monthsOf(MONTH_ROWS, '2026-12-02T04:00:00Z');
  assert.equal(monthSpoken(M.all[0]), 'September (partial; nearest saved price)');
  assert.equal(monthSpoken(M.all.at(-1)), 'December so far (1 trading day)');
  assert.equal(monthSpoken(M.all[2]), 'November');
});

test('months: the redraw key changes at midnight ET on the 1st with no new data', () => {
  const D = raceData(racePayload(MONTH_ROWS.slice(0, 5)), null, ms('2026-12-01T04:59:00Z'));
  assert.notEqual(chartStatusKey(D, ms('2026-12-01T04:59:00Z')), chartStatusKey(D, ms('2026-12-01T05:01:00Z')));
  assert.equal(chartStatusKey(D, ms('2026-12-01T05:01:00Z')), chartStatusKey(D, ms('2026-12-01T06:00:00Z')));
});

// A minimal svg stand-in: enough of the DOM for drawMonths, text measured from its length.
function fakeSvg(charW) {
  const mk = tag => {
    const n = { tag, attrs: {}, children: [], textContent: '', parent: null,
      setAttribute(k, v) { this.attrs[k] = String(v); }, append(c) { c.parent = this; this.children.push(c); },
      replaceChildren() { this.children = []; }, remove() { this.parent.children = this.parent.children.filter(x => x !== this); },
      getComputedTextLength() { return this.textContent.length * charW(this.attrs.class || ''); } };
    return n;
  };
  return { svg: mk('svg'), doc: { createElementNS: (_, tag) => mk(tag) } };
}
const textsOf = n => [n, ...n.children.flatMap(textsOf)].filter(x => x.tag === 'text');

test('months: TV value labels never overlap, at six months with Club and S&P 500 close together', () => {
  // Six months, each with Club and S&P 500 a few tenths apart (labels as wide as "−10.1%").
  const rows = [['2026-05-29T20:01:00Z', 0, 100]];
  const ends = ['2026-06-30', '2026-07-31', '2026-08-31', '2026-09-30', '2026-10-30', '2026-11-30'];
  const mv = [-0.101, 0.052, -0.04, -0.041, 0.031, -0.095], sp = [-0.095, 0.047, -0.036, -0.04, 0.028, -0.092];
  let c = 1, q = 100;
  ends.forEach((d, i) => { c *= 1 + mv[i]; q *= 1 + sp[i]; rows.push([`${d}T20:01:00Z`, c - 1, q]); });
  const M = monthData(raceData(racePayload(rows, { statement: { date: '2026-05-29' } }), null, ms('2026-12-01T15:00:00Z')), { nowMs: ms('2026-12-01T15:00:00Z') });
  assert.equal(M.rows.length, 6);
  const old = globalThis.document;
  const { svg, doc } = fakeSvg(cls => (cls.includes('mb-val') ? 32 * 0.56 : cls.includes('mb-sub') ? 21 * 0.5 : 30 * 0.55));
  globalThis.document = doc;
  try {
    const o = { W: 1250, H: 700, L: 90, R: 1240, T: 6, valFs: 32, monFs: 30, subFs: 21, gapFs: 28, legendFs: 0, hatch: 14, barStroke: 2, maxBar: 120, id: 'tv', shortSub: true, noDagger: true };
    const G = drawMonths(svg, M, o);
    assert.notEqual(G.mode, 'center', 'centred labels would collide at this width');
    const boxes = textsOf(svg).filter(t => t.attrs.class.includes('mb-val')).map(t => {
      const w = t.textContent.length * 32 * 0.56, x = Number(t.attrs.x), y = Number(t.attrs.y);
      const x0 = t.attrs['text-anchor'] === 'end' ? x - w : t.attrs['text-anchor'] === 'start' ? x : x - w / 2;
      return { t: t.textContent, x0, x1: x0 + w, y0: y - 32, y1: y };
    });
    assert.equal(boxes.length, 12);
    for (let i = 0; i < boxes.length; i++) for (let j = i + 1; j < boxes.length; j++) {
      const a = boxes[i], b = boxes[j];
      const overlap = Math.min(a.x1, b.x1) > Math.max(a.x0, b.x0) && Math.min(a.y1, b.y1) > Math.max(a.y0, b.y0);
      assert.ok(!overlap, `${a.t} and ${b.t} overlap`);
    }
    assert.ok(boxes.every(b => b.x1 <= o.W && b.x0 >= 0), 'no label past the edges');
    assert.ok(textsOf(svg).every(t => !t.textContent.includes('†')), 'no † on the TV');
  } finally { globalThis.document = old; }
});

test('portfolio page ?chart= picks the view: All saved history by default, bars on request', () => {
  for (const p of [null, '', 'all', 'since', 'line', 'nonsense', 'toString', '__proto__', 'constructor']) assert.equal(webChartView(p, true), 'all', String(p));
  assert.equal(webChartView('week', true), 'week');
  assert.equal(webChartView('week', false), 'all');   // no "This week" yet: the default
  for (const p of ['month', 'months']) { assert.equal(webChartView(p, true), 'month'); assert.equal(webChartView(p, false), 'month'); }
  // A view id maps to itself, so the page can pass its current chip through again.
  for (const v of ['all', 'week', 'month']) assert.equal(webChartView(v, true), v);
});

test('TV ?panel= and ?chart= pick the chart mode: the line by default, bars only on request', () => {
  assert.deepEqual(tvChartMode(null, null), { panel: null, chart: 'line' });
  assert.deepEqual(tvChartMode('chart', null), { panel: 'chart', chart: 'line' });
  assert.deepEqual(tvChartMode('chart', 'line'), { panel: 'chart', chart: 'line' });
  assert.deepEqual(tvChartMode(null, 'line'), { panel: null, chart: 'line' });
  assert.deepEqual(tvChartMode('months', null), { panel: 'chart', chart: 'months' });
  assert.deepEqual(tvChartMode('months', 'line'), { panel: 'chart', chart: 'months' });   // the pinned bars win
  assert.deepEqual(tvChartMode(null, 'months'), { panel: null, chart: 'months' });
  assert.deepEqual(tvChartMode('chart', 'months'), { panel: 'chart', chart: 'months' });
  assert.deepEqual(tvChartMode('movers', 'months'), { panel: 'movers', chart: 'months' });
  assert.deepEqual(tvChartMode('h2', 'nonsense'), { panel: 'h2', chart: 'line' });
});

// ---------- guards found by the local-model UI audit (Dec 10, 2026) ----------
import { fmtUsd, fmtSignedUsd, fmtPct, fmtWeight, fmtPrice, fmtDollarPrice, fmtPerShare, fmtShortDate, fmtDay, fmtTime, MISSING,
  moveHeadline, legSides, topAndBottom, ratingsCount, projectionStatus } from '../web/core.js';
import { sparkline, moveColor, outlookSvg, timeChart } from '../web/ui.js';

test('formatters print a dash for a figure the payload does not carry, never NaN or a fake +0%', () => {
  for (const x of [null, undefined, NaN, Infinity, -Infinity, '']) {
    for (const f of [fmtUsd, fmtSignedUsd, fmtPct, fmtWeight, fmtPrice, fmtDollarPrice, fmtPerShare]) assert.equal(f(x), MISSING, `${f.name}(${x})`);
  }
  assert.equal(fmtPct(0.0123, 1), '+1.2%');
  assert.equal(fmtPct('-0.40', 0), '−40%');
  assert.equal(fmtPrice('307.155'), '307.16');
  assert.equal(fmtDollarPrice(96.03), '$96.03');
  assert.equal(fmtUsd(4.32, true), '$4.32');
  assert.equal(fmtPerShare('0.16875'), '$0.169');
  assert.equal(fmtPerShare('1.5'), '$1.50');
});

test('dates not on record print a dash instead of throwing RangeError', () => {
  for (const f of [fmtShortDate, fmtDay, fmtTime]) {
    assert.equal(f(NaN), MISSING);
    assert.equal(f(Date.parse('undefinedT16:00:00Z')), MISSING);
    assert.equal(f(new Date('nope')), MISSING);
  }
  assert.equal(fmtShortDate(Date.parse('2026-12-09T16:00:00Z')), 'Dec 9');
});

test('a day that bought and sold one symbol is not "We made no trades", and both pages put it on the buy side', () => {
  const leg = (symbol, kind) => ({ symbol, name: symbol, kind, trades: [{ type: 'buy', price: '1' }, { type: 'sell', price: '1' }] });
  assert.equal(moveHeadline({ legs: [leg('AAPL', 'mixed')] }), 'We bought and sold AAPL.');
  assert.match(moveHeadline({ legs: [leg('MSFT', 'exit'), leg('AAPL', 'mixed')] }), /^We sold MSFT, and bought and sold AAPL\.$/);
  const m = { legs: [leg('MSFT', 'exit'), leg('SPY', 'trim'), leg('AAPL', 'mixed'), leg('MU', 'open'), leg('NVDA', 'add')] };
  const { sold, bought } = legSides(m);
  assert.deepEqual(sold.map(l => l.symbol), ['MSFT', 'SPY']);
  assert.deepEqual(bought.map(l => l.symbol), ['AAPL', 'MU', 'NVDA']);
  assert.equal(sold.length + bought.length, m.legs.length, 'every leg is shown on one side');
});

test('biggest and smallest movers never list one holding twice', () => {
  const rows = ['A', 'B', 'C', 'D'];
  const { top, bottom } = topAndBottom(rows, 3);
  assert.deepEqual(top, ['A', 'B', 'C']);
  assert.deepEqual(bottom, ['D']);
  assert.equal(new Set([...top, ...bottom]).size, top.length + bottom.length);
  assert.deepEqual(topAndBottom(['A', 'B', 'C', 'D', 'E', 'F', 'G'], 3).bottom, ['G', 'F', 'E']);
  assert.deepEqual(topAndBottom([], 3), { top: [], bottom: [] });
});

test('ratings count: null when the target has no buy/hold/sell split (Sept 22 baseline shape)', () => {
  assert.equal(ratingsCount({ buy: 15, hold: 8, sell: 6 }), 29);
  assert.equal(ratingsCount({ mean: '346', analysts: 44 }), null);
  assert.equal(ratingsCount(null), null);
  assert.equal(ratingsCount({ buy: 3 }), 3);
});

test('projection rows: a field the record leaves out is null, not NaN', () => {
  const p = full();
  const rec = structuredClone(p.projections.at(-1));
  for (const h of rec.holdings) { delete h.beta; delete h.capm_return; delete h.implied_return; }
  const ps = projectionStatus({ ...p, projections: [rec] }, new Map(), Date.now());
  assert.ok(ps.rows.every(r => r.beta === null && r.capm === null && r.implied === null));
  assert.equal(ps.port.beta.value, null);
  const svg = outlookSvg(ps.rows, { w: 700 });
  assert.doesNotMatch(svg, /NaN|undefined/);
});

test('outlook dots: no "NaN ratings" for a target without a buy/hold/sell split', () => {
  const rows = [{ symbol: 'AAPL', price: '300', beta: 1.1, capm: 0.08, implied: 0.1, target: { low: '250', high: '400', mean: '330', analysts: 40 } }];
  const svg = outlookSvg(rows, { w: 700 });
  assert.doesNotMatch(svg, /NaN|undefined/);
  assert.match(svg, /aria-label="AAPL: analysts 10\.0%"/);
});

test('sparkline: a missing or zero base price is left out, so the line still draws', () => {
  const vals = [10, 11, 12, 11.5];
  for (const base of [NaN, Number(undefined), Number(null), null]) {
    const s = sparkline(vals, { base });
    assert.doesNotMatch(s, /NaN/, `base ${base}`);
    assert.doesNotMatch(s, /spark-base/);
    assert.match(s, /class="spark-line" d="M/);
  }
  assert.match(sparkline(vals, { base: 10.5 }), /spark-base/);
});

test('day-move colour: a missing move is the neutral colour, never rgb(NaN,...)', () => {
  for (const x of [NaN, undefined, null, Infinity]) assert.equal(moveColor(x), 'rgb(38,48,64)');
  assert.equal(moveColor(0), 'rgb(38,48,64)');
  assert.notEqual(moveColor(0.03), moveColor(-0.03));
});

// Design pass: a chart's height follows its width so a wide card does not flatten it into a strip.
test('fitHeight: phone height under 560px, then 30% of the width between base and 1.5 x base', () => {
  const h = fitHeight(240, 320);
  assert.equal(h(400), 240);
  assert.equal(h(700), 320);   // 30% is 210, below the base
  assert.equal(h(1200), 360);  // 30% of 1200
  assert.equal(h(2400), 480);  // capped at 1.5 x base
});

// Text colours are WCAG AA (4.5:1) on all three surfaces, light and dark (ui_audit low-contrast).
test('site.css text colours reach 4.5:1 on bg, surface and surface2 in both themes', () => {
  const css = readFileSync(new URL('../web/site.css', import.meta.url), 'utf8');
  const lum = h => { const c = [1, 3, 5].map(i => parseInt(h.slice(i, i + 2), 16) / 255).map(x => (x <= 0.03928 ? x / 12.92 : ((x + 0.055) / 1.055) ** 2.4)); return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]; };
  const ratio = (a, b) => { const [x, y] = [lum(a), lum(b)].sort((p, q) => q - p); return (x + 0.05) / (y + 0.05); };
  const block = sel => { const i = css.indexOf(sel); const body = css.slice(css.indexOf('{', i) + 1, css.indexOf('}', i)); return Object.fromEntries([...body.matchAll(/--([a-z0-9-]+):\s*(#[0-9a-f]{6})/gi)].map(m => [m[1], m[2]])); };
  for (const theme of [block(':root {'), block(':root[data-theme="dark"] {')]) {
    for (const t of ['text', 'muted', 'faint', 'up', 'down', 'gold']) {
      for (const s of ['bg', 'surface', 'surface2']) assert.ok(ratio(theme[t], theme[s]) >= 4.5, `${t} on ${s}: ${ratio(theme[t], theme[s]).toFixed(2)}`);
    }
  }
});

// Design pass: every sortable table (holdings, outlook, dividends) sorts through sortRows.
test('sortRows: numbers as numbers, missing values last both ways, stable ties', () => {
  const rows = [{ symbol: 'NVDA', v: 2 }, { symbol: 'BRK/B', v: null }, { symbol: 'AAPL', v: 10 }, { symbol: 'AMD', v: 2 }, { symbol: 'SPY', v: NaN }];
  const ids = (dir, get = r => r.v) => sortRows(rows, get, dir).map(r => r.symbol).join(' ');
  assert.equal(ids(1), 'AMD NVDA AAPL BRK/B SPY');    // 2, 2, 10 (not "10" before "2"), then the blanks
  assert.equal(ids(-1), 'AAPL AMD NVDA BRK/B SPY');   // blanks stay last; ties stay by symbol
  assert.equal(sortRows([{ symbol: 'x', d: 'Dec 10' }, { symbol: 'y', d: 'Dec 9' }], r => r.d, 1).map(r => r.d).join(), 'Dec 9,Dec 10');
  assert.equal(sortRows([{ symbol: 'a', d: '' }, { symbol: 'b', d: '2026-12-14' }], r => r.d, 1)[0].symbol, 'b');
  assert.equal(rows[0].symbol, 'NVDA', 'the input is not reordered');
});

test('TV end labels stay inside the plot when many series end together (#88)', () => {
  const w = 1200, h = 600, padT = 24, padB = 48, font = 22;
  const days = [0, 1, 2, 3].map(i => Date.UTC(2026, 11, 1 + i));
  // five series that all end at the lowest value: pushed apart, the stack used to run past the plot's foot
  const series = [0, 1, 2, 3, 4].map(k => ({ id: `s${k}`, name: `Series ${k}`, cls: 'club',
    points: days.map((t, i) => ({ t, y: i === 3 ? 0 : 10 + k })) }));
  const svg = timeChart(series, { w, h, fmt: v => v.toFixed(1), padT, padB, font });
  const ys = cls => [...svg.matchAll(new RegExp(`class="${cls} club" x="[^"]+" y="([^"]+)"`, 'g'))].map(m => Number(m[1]));
  const values = ys('endvalue'), labels = ys('endlabel');
  assert.equal(values.length, 5);
  for (const y of values) assert.ok(y <= h - padB + 0.1, `value baseline ${y} past the plot's foot ${h - padB}`);
  for (const y of labels) assert.ok(y >= padT, `label ${y} above the plot`);
  const sorted = [...labels].sort((a, b) => a - b);
  for (let i = 1; i < sorted.length; i++) assert.ok(sorted[i] - sorted[i - 1] >= font * 2.3 - 0.2, 'labels do not overlap');
  // one series: the label sits beside its line's end, not moved
  const one = timeChart([series[0]], { w, h, fmt: v => v.toFixed(1), padT, padB, font });
  assert.match(one, /class="endvalue club"/);
});

// ---------- next up (TV) ----------
import { upcomingEvents, daysBetween } from '../web/core.js';
test('next up: a dividend already paid is not listed as a payday; an owed one is kept', () => {
  const P = { dividends: [
    { symbol: 'LIN', status: 'paid', pay_date: '2026-12-17', per_share: '1.60', amount: '6.40' },
    { symbol: 'NVDA', status: 'owed', pay_date: '2026-12-17', per_share: '0.25', amount: '3.00' },
    { symbol: 'MSFT', pay_date: '2026-12-18', per_share: '0.91' },
  ] };
  assert.deepEqual(upcomingEvents(P, '2026-12-17').map(e => `${e.symbol} ${e.kind}`), ['NVDA pay']);
});
test('next up: events from today through the window, owed pay dates included, oldest first', () => {
  const P = { calendar_events: { events: [
    { symbol: 'MU', type: 'earnings', date: '2026-12-17', time: 'after close', confirmed: true },
    { symbol: 'UPS', type: 'earnings', date: '2027-01-26', confirmed: false },
    { symbol: 'MSFT', type: 'ex_dividend', date: '2027-02-18', amount: '0.98' },
    { symbol: 'LIN', type: 'ex_dividend', date: '2027-01-05', amount: '1.60' },
    { symbol: 'OLD', type: 'earnings', date: '2026-12-16' },
    { symbol: 'X', type: 'split', date: '2026-12-20' },
  ] }, dividends: [{ symbol: 'NVDA', status: 'owed', pay_date: '2026-12-23', per_share: '0.01', amount: '0.12' }, { symbol: 'LIN', status: 'owed', pay_date: '2026-12-17', per_share: '1.5' }] };
  const ev = upcomingEvents(P, '2026-12-17', 60);
  assert.deepEqual(ev.map(e => `${e.date} ${e.symbol} ${e.kind}`), ['2026-12-17 LIN pay', '2026-12-17 MU earn', '2026-12-23 NVDA pay', '2027-01-05 LIN ex', '2027-01-26 UPS earn']);
  assert.equal(upcomingEvents({}, '2026-12-17').length, 0);
  assert.equal(daysBetween('2026-12-17', '2026-12-17'), 0);
  assert.equal(daysBetween('2026-12-31', '2027-01-02'), 2);
  assert.equal(daysBetween('2027-03-13', '2027-03-15'), 2);   // across the DST change
});
