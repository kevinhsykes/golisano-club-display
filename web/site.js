// Shared shell for the web pages: data loading, the top bar, the price notice and small helpers.
import { fetchJson, mergeQuotes, marketStatus, freshness, priceNotice, delayNotice, newestQuote, oldestQuote, STATUS_LABEL, fmtTime, fmtDay, el } from './core.js';

export const params = new URLSearchParams(location.search);
const samePath = v => (v && !/^[a-z]+:|^\/\//i.test(v) ? v : null);
export const CONFIG = {
  data: samePath(params.get('data')) || 'data/portfolio.json',
  hideAmounts: params.get('amounts') === 'hide',
  now: params.get('now') ? new Date(params.get('now')) : null,
};
if (params.get('theme')) document.documentElement.dataset.theme = params.get('theme');
export const now = () => CONFIG.now || new Date();
export const $ = id => document.getElementById(id);
// Keep ?data, ?amounts and ?theme when moving between pages.
export function link(href) {
  const keep = new URLSearchParams();
  for (const k of ['data', 'amounts', 'theme']) if (params.get(k)) keep.set(k, params.get(k));
  const q = keep.toString();
  return q ? `${href}${href.includes('?') ? '&' : '?'}${q}` : href;
}

const PAGES = [['index.html', 'Portfolio'], ['moves.html', 'Moves'], ['trades.html', 'Trades'], ['tv.html', 'TV']];
export function topbar(current) {
  const bar = el('header', { class: 'topbar' }, el('div', { class: 'wrap' },
    el('a', { class: 'brand', href: link('index.html') }, el('small', {}, 'Golisano Institute'), el('b', {}, 'Investment Club')),
    el('nav', { class: 'nav', 'aria-label': 'Pages' }, ...PAGES.map(([h, t]) => el('a', { href: link(h), 'aria-current': h === current ? 'page' : null }, t))),
    el('div', { class: 'status' }, el('span', { class: 'mkt', id: 'mkt' }, '…'), el('span', { class: 'chip-notice', id: 'notice' }, 'Saved prices, not a live feed'), el('span', { class: 'asof', id: 'asof' }))));
  document.body.prepend(bar);
}

// Loads the payload, applies ?amounts=hide, and returns it. Pages call render() again after refresh().
export async function loadPayload() {
  const p = await fetchJson(CONFIG.data);
  if (CONFIG.hideAmounts && p.amounts === 'shown') p.amounts = 'shown-hidden';
  return p;
}
export const dollarsShown = p => p.amounts === 'shown';
export const computeBase = p => (p.amounts === 'shown-hidden' ? { ...p, amounts: 'shown' } : p);

export async function refresh(p) {
  try {
    if (!p.live_quotes_url) return false;
    const snap = await fetchJson(p.live_quotes_url);
    if (!mergeQuotes(p, snap)) return false;
    for (const w of p.watch || []) { const q = snap.quotes.find(x => x.symbol === w.symbol); if (q) { w.price = q.price; w.previous_close = q.previous_close; } }
    return true;
  } catch { return false; }
}

// Market state, the required notice (always), and a note or an alarm only when it is needed.
export function renderStatus(p) {
  const st = marketStatus(now(), p.calendar);
  const fr = freshness(p.quotes.items, st, now(), p.quotes.meta?.delay_minutes || 0);
  const n = priceNotice(fr, st);
  $('mkt').className = `mkt ${st.state}`;
  $('mkt').textContent = st.holiday ? 'Market holiday' : STATUS_LABEL[st.state];
  $('notice').textContent = delayNotice(p);
  $('asof').textContent = n.tone === 'alarm' ? '' : n.text;
  const line = $('notice-line');
  if (line) {
    line.className = `notice-line ${n.tone === 'note' ? 'note' : ''}`;
    line.textContent = `${delayNotice(p)} · ${n.tone === 'alarm' ? 'not updating' : n.text} · quotes ${fmtTime(oldestQuote(p.quotes.items))}–${fmtTime(newestQuote(p.quotes.items))}, ${fmtDay(newestQuote(p.quotes.items))}`;
  }
  const a = $('alarm');
  if (a) { a.hidden = n.tone !== 'alarm'; a.textContent = n.text; }
  return { st, fr, n };
}

export function footer(p, extra = []) {
  const src = p.quotes.meta?.attribution || [...new Set(p.quotes.items.map(q => q.provider))].join(', ');
  const f = el('footer', { class: 'site' }, el('div', { class: 'wrap' },
    el('p', {}, p.disclosure),
    ...extra,
    el('p', {}, `Prices: ${src}. Saved prices, not a live feed. Educational display, not investment advice. Past results do not predict future ones.`)));
  document.body.append(f);
}
