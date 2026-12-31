// Shared shell for the web pages: data loading, the top bar and its page menu, the price notice, theme and learn mode,
// the command palette (Cmd/Ctrl-K), keyboard shortcuts, URL state and small helpers. No dependencies.
import { fetchJson, mergeQuotes, marketStatus, freshness, priceNotice, noticeLine, alarmText, STATUS_LABEL, el, sortRows, tickerNews, agoShort, etParts } from './core.js';
import { installCards } from './cards.js';
import { seenStatus, newestQuote } from './core.js';

export const params = new URLSearchParams(location.search);
const samePath = v => (v && !/^[a-z]+:|^\/\//i.test(v) ? v : null);
export const CONFIG = {
  data: samePath(params.get('data')) || 'data/portfolio.json',
  hideAmounts: params.get('amounts') === 'hide',
  now: params.get('now') ? new Date(params.get('now')) : null,
  marketNews: samePath(params.get('marketnews')) || 'data/market-news.json',   // a test file (same site only)
};
export const now = () => CONFIG.now || new Date();
export const $ = id => document.getElementById(id);

// ---------- preferences (theme, learn mode): URL first, then this browser's saved choice ----------
const store = {
  get(k) { try { return localStorage.getItem(`club.${k}`); } catch { return null; } },
  set(k, v) { try { v === null ? localStorage.removeItem(`club.${k}`) : localStorage.setItem(`club.${k}`, v); } catch { /* private mode */ } },
};
const THEMES = ['system', 'light', 'dark'];
export function theme() { return params.get('theme') || store.get('theme') || 'system'; }
function applyTheme(t) {
  if (t === 'light' || t === 'dark') document.documentElement.dataset.theme = t;
  else delete document.documentElement.dataset.theme;
  // the icon button explains itself in a hover hint (desktop) and the Menu panel's button in words (issue #94):
  // phones never show a `title`, so neither uses one
  const name = THEME_NAME[t] || t;
  const b = document.getElementById('theme-btn');
  if (b) { b.dataset.mode = t; b.setAttribute('aria-label', `Theme: ${name}. Change theme`); b.dataset.hint = `Theme: ${name} (T)`; }
  const m = document.getElementById('theme-btn-m');
  if (m) { m.dataset.mode = t; m.querySelector('b').textContent = name; }
}
const THEME_NAME = { system: 'Auto', light: 'Light', dark: 'Dark' };
export function setTheme(t) {
  store.set('theme', t === 'system' ? null : t);
  if (params.get('theme')) { params.delete('theme'); window.history.replaceState(null, '', `${location.pathname}${params.toString() ? '?' + params : ''}${location.hash}`); }
  applyTheme(t);
  dispatchEvent(new CustomEvent('club:theme', { detail: t }));
}
applyTheme(theme());
export const learnOn = () => (params.get('learn') ? params.get('learn') === '1' : store.get('learn') === '1');
export function setLearn(on) {
  store.set('learn', on ? '1' : null);
  if (params.has('learn')) { params.delete('learn'); window.history.replaceState(null, '', `${location.pathname}${params.toString() ? '?' + params : ''}${location.hash}`); }
  document.documentElement.classList.toggle('learn', on);
  for (const id of ['learn-btn', 'learn-btn-m']) document.getElementById(id)?.setAttribute('aria-pressed', String(on));
  const m = document.getElementById('learn-btn-m');
  if (m) m.querySelector('b').textContent = on ? 'On' : 'Off';
  applyLearn(document);
}
document.documentElement.classList.toggle('learn', learnOn());

// Keep ?data and ?amounts when moving between pages. Theme and learn live in this browser's storage.
export function link(href) {
  const keep = new URLSearchParams();
  for (const k of ['data', 'amounts', 'now']) if (params.get(k)) keep.set(k, params.get(k));
  const q = keep.toString();
  if (!q) return href;
  const [path, hash = ''] = href.split('#');
  return `${path}${path.includes('?') ? '&' : '?'}${q}${hash ? '#' + hash : ''}`;
}

// The day page for a chart point's time (its date in New York): a chart's onPick opens it.
export const dayHref = t => link(`day.html?d=${etParts(new Date(t)).ymd}`);
export const openDay = t => { location.href = dayHref(t); };

// ---------- URL state: every view a shareable link ----------
// state.get('range', '3m'); state.set({ range: '1m' }) rewrites the address bar without a reload.
// Values equal to the page's default are left out so links stay short.
export const state = {
  defaults: {},
  get(k, d) { if (d !== undefined) this.defaults[k] = d; const v = new URLSearchParams(location.search).get(k); return v === null ? d : v; },
  list(k, d = []) { const v = this.get(k, null); return v === null ? d : v ? v.split(',') : []; },
  set(obj) {
    const p = new URLSearchParams(location.search);
    for (const [k, v] of Object.entries(obj)) {
      const s = Array.isArray(v) ? v.join(',') : v;
      const def = Array.isArray(this.defaults[k]) ? this.defaults[k].join(',') : this.defaults[k];
      if (s === null || s === undefined || s === def || s === '') p.delete(k); else p.set(k, s);
    }
    const q = p.toString();
    window.history.replaceState(null, '', `${location.pathname}${q ? '?' + q : ''}${location.hash}`);
  },
};

// ---------- glossary (learn mode) ----------
export const GLOSSARY = {
  twr: ['Time-weighted return', 'Growth of the portfolio with the effect of money moved in or out removed, so buying more shares is not counted as gain.'],
  beta: ['Beta', 'How much a stock has tended to move when the S&P 500 moves 1%. Beta 1.5 means about 1.5% on average; it is history, not a promise.'],
  capm: ['CAPM', 'Capital Asset Pricing Model: expected return = risk-free rate + beta × the extra return investors expect from stocks.'],
  basis: ['Cost basis', 'What the club paid for the shares it holds, including fees. Gain is today\'s value minus this.'],
  avgcost: ['Average cost', 'Cost basis divided by shares held. A sale removes shares at this average, so it does not change.'],
  realized: ['Realized gain', 'Gain or loss locked in by selling: sale proceeds minus the average cost of the shares sold.'],
  unrealized: ['Unrealized gain', 'Gain or loss on shares still held: today\'s value minus their cost. It changes every day until we sell.'],
  dividend: ['Dividend', 'Cash a company pays to shareholders, usually every quarter.'],
  exdate: ['Ex-dividend date', 'To receive a dividend you must own the shares before this day starts. Buying on the ex-date is too late.'],
  drawdown: ['Drawdown', 'How far the portfolio is below its highest point so far. The maximum drawdown is the worst such fall.'],
  vol: ['Volatility', 'How much returns swing from day to day, scaled to a year (standard deviation × √252). Higher means a bumpier ride.'],
  corr: ['Correlation', 'How closely two stocks move together, from −1 (opposite) through 0 (unrelated) to +1 (in step).'],
  contrib: ['Contribution', 'A holding\'s part of the portfolio\'s return: its gain or loss that day (shares bought or sold that day included) divided by the portfolio\'s value at the start of the day. With no trade that day, that is its weight × its own return. The parts add up to the total.'],
  weight: ['Weight', 'A holding\'s share of the portfolio\'s market value.'],
  benchmark: ['Benchmark', 'What we compare ourselves with. The club\'s investment policy uses the S&P 500 (SPY).'],
  target: ['Analyst target', 'The price analysts expect in 12 months. The consensus is their average; targets are often wrong.'],
  riskfree: ['Risk-free rate', 'What a 1-year U.S. Treasury bill pays: the return you can get with almost no risk.'],
  premium: ['Market risk premium', 'The extra yearly return investors expect from stocks over the risk-free rate.'],
  lot: ['Lot', 'One purchase of a stock: its date, shares and price. A position can be several lots.'],
  supersector: ['Cyclical, sensitive, defensive', 'Morningstar groups sectors by how they move with the economy. Cyclical (consumer discretionary, financials, materials, real estate): in general betas above 1. Sensitive (communication, energy, industrials, technology): betas near 1. Defensive (consumer staples, health care, utilities): betas below 1. The sector colours follow these groups; SPY (Fund) is slate because it holds every sector.'],
  hhi: ['Effective holdings', '1 ÷ the sum of squared weights. 18 equal holdings would score 18; a big position pulls it down.'],
  cone: ['Range of outcomes', 'Where the value could be under a simple random-walk model: half the paths end inside the dark band, 90% inside the light one.'],
  equalweight: ['Equal weight', 'Every stock gets the same share. RSP holds the S&P 500 this way, so it is less tilted to the largest companies.'],
  index: ['Index', 'Amounts are hidden, so values are shown as an index: 100 on Sept 22, 2026.'],
};
// <span data-learn="beta">Beta</span> gets a one-line explainer under it in learn mode, and a card on hover, focus or tap (cards.js).
export function applyLearn(root = document) {
  const on = document.documentElement.classList.contains('learn');
  root.querySelectorAll('[data-learn]').forEach(n => {
    const g = GLOSSARY[n.dataset.learn];
    if (!g) return;
    n.classList.add('term');   // its card (cards.js) shows on hover, focus and tap; no title, which phones never show
    const next = n.nextElementSibling;
    const has = next && next.classList.contains('learn-line') && next.dataset.for === n.dataset.learn;
    if (on && !has) { const s = el('span', { class: 'learn-line', 'data-for': n.dataset.learn }, g[1]); n.after(s); }
    if (!on && has) next.remove();
  });
}
export const term = (key, text) => `<span data-learn="${key}">${text}</span>`;

// ---------- pages ----------
// The order follows the questions members ask, most often first (council of Claude Opus, GLM and
// Kimi, Dec 17, 2026): how are we doing (Overview), what did we trade (Trades), why (Performance,
// then one day of it), what we own and its risk and outlook, income and dates, then the printable
// Report. The phone Menu uses the same order. Shortcuts go by letter (G T, G P...), not position.
export const PAGES = [
  ['index.html', 'Overview', 'o', 'Value, performance, holdings'],
  ['trades.html', 'Trades', 't', 'Every trade day, realized results, since we sold'],
  ['performance.html', 'Performance', 'p', 'What drove the return; trade switch checks'],
  ['day.html', 'Days', 'y', 'Any day since Sept 22: the club, the S&P 500, every holding'],
  ['allocation.html', 'Allocation', 'a', 'Treemap, industries, concentration'],
  ['risk.html', 'Risk', 'r', 'Beta, drawdown, volatility, correlation, what-if'],
  ['outlook.html', 'Outlook', 'u', 'Analyst targets, CAPM, scorecard, range of outcomes'],
  ['dividends.html', 'Dividends', 'd', 'Payments, income by month'],
  ['calendar.html', 'Calendar', 'c', 'Ex-dividend and earnings dates'],
  ['report.html', 'Report', 'm', 'Printable monthly report'],
];
const MORE = [['moves.html', 'Trade memos', 'Latest trade day in plain words'], ['methods.html', 'Methods and sources', 'How every number is made'], ['tv.html', 'Cafe TV', 'The full-screen display']];

// The top bar: brand, the 10 pages, search, learn mode and theme. Below 1180px wide (COMPACT) the pages
// fold into a "Menu" button that opens a panel. The market status and the required notice are not in
// the bar: they start the line under it (#notice-line), which every page has.
const COMPACT = '(max-width: 1179.98px)';
export function topbar(current) {
  const icon = (d, extra = '') => `<svg viewBox="0 0 20 20" width="18" height="18" aria-hidden="true" ${extra}><path d="${d}" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"/></svg>`;
  const menuBtn = el('button', { class: 'ibtn menu-btn', id: 'menu-btn', type: 'button', 'aria-expanded': 'false', 'aria-controls': 'site-nav', title: 'Pages' });
  menuBtn.innerHTML = `${icon('M3 5.5h14M3 10h14M3 14.5h14')}<span class="menu-lbl">Menu</span>`;
  const bar = el('header', { class: 'topbar' }, el('div', { class: 'wrap' },
    el('a', { class: 'brand', href: link('index.html') }, el('small', {}, 'Golisano Institute'), el('b', {}, 'Investment Club')),
    menuBtn,
    el('nav', { class: 'nav', id: 'site-nav', 'aria-label': 'Pages' }, ...PAGES.map(([h, t, , sub]) =>
      el('a', { href: link(h), 'aria-current': h === current ? 'page' : null }, el('span', { class: 'nav-t' }, t), el('small', { class: 'nav-sub' }, sub)))),
    el('div', { class: 'tools' })));
  const tools = bar.querySelector('.tools');
  tools.innerHTML = `<button class="ibtn kbtn" id="cmdk-btn" type="button" aria-label="Search pages and holdings" data-hint="Search (Ctrl K or /)">${icon('M8.5 14.5a6 6 0 1 0 0-12 6 6 0 0 0 0 12ZM13 13l4.5 4.5')}<kbd>${/Mac|iPhone|iPad/.test(navigator.platform) ? '⌘' : 'Ctrl'} K</kbd></button>
    <button class="ibtn" id="learn-btn" type="button" aria-pressed="${learnOn()}" data-hint="Learn mode: plain-English explainers (L)" aria-label="Learn mode: plain-English explainers">${icon('M3 5.5 10 2.5l7 3-7 3-7-3ZM6 7v4.5c1.2 1.3 2.6 2 4 2s2.8-.7 4-2V7M17 5.5V11')}</button>
    <button class="ibtn" id="theme-btn" type="button" data-mode="${theme()}">${icon('M10 3v1.5M10 15.5V17M3 10h1.5M15.5 10H17M5 5l1 1M14 14l1 1M5 15l1-1M14 6l1-1M10 13.2a3.2 3.2 0 1 0 0-6.4 3.2 3.2 0 0 0 0 6.4Z', 'class="i-light"')}${icon('M16 12.2A6.5 6.5 0 0 1 7.8 4a6.5 6.5 0 1 0 8.2 8.2Z', 'class="i-dark"')}${icon('M3 4.5h14v9H3zM7.5 16.5h5', 'class="i-system"')}</button>`;
  // the same two settings, in words, at the end of the Menu panel (phones and narrow windows)
  const mt = el('div', { class: 'menu-tools' });
  mt.innerHTML = `<button class="mtbtn" id="learn-btn-m" type="button" aria-pressed="${learnOn()}">Learn mode<small>plain-English explainers</small><b>${learnOn() ? 'On' : 'Off'}</b></button>
    <button class="mtbtn" id="theme-btn-m" type="button">Theme<small>Auto follows this device</small><b></b></button>`;
  bar.querySelector('.nav').append(mt);
  document.body.prepend(bar);
  applyTheme(theme());
  const nextTheme = () => setTheme(THEMES[(THEMES.indexOf(theme()) + 1) % 3]);
  $('theme-btn').onclick = $('theme-btn-m').onclick = nextTheme;
  $('learn-btn').onclick = $('learn-btn-m').onclick = () => setLearn(!learnOn());
  $('cmdk-btn').onclick = () => palette.open();
  pageMenu(bar, menuBtn, bar.querySelector('.nav'));
  noticeLineShell();
  // the overview opens with the portfolio's value; its "Market-wide news" section lists these headlines in full
  if (current !== 'index.html') newsBar();
  installKeys();
  installCards();
}

// The compact page menu: a disclosure button and its panel. Enter or Space opens it and focuses the
// current page; Tab moves through the pages; Escape, a click outside or tabbing out closes it.
function pageMenu(bar, btn, nav) {
  const isOpen = () => btn.getAttribute('aria-expanded') === 'true';
  const setOpen = (on, refocus = false) => {
    btn.setAttribute('aria-expanded', String(on));
    bar.classList.toggle('menu-open', on);
    if (on) (nav.querySelector('[aria-current]') || nav.querySelector('a'))?.focus();
    else if (refocus) btn.focus();
  };
  btn.onclick = () => setOpen(!isOpen());
  document.addEventListener('keydown', e => { if (e.key === 'Escape' && isOpen()) { e.preventDefault(); e.stopPropagation(); setOpen(false, true); } }, true);
  document.addEventListener('click', e => { if (isOpen() && !nav.contains(e.target) && !btn.contains(e.target)) setOpen(false); });
  nav.addEventListener('focusout', e => { if (isOpen() && e.relatedTarget && !nav.contains(e.relatedTarget) && e.relatedTarget !== btn) setOpen(false); });
  window.matchMedia?.(COMPACT).addEventListener?.('change', () => setOpen(false));
}

// Every page starts the line under the bar with the notice at once, before (or without) the data.
function noticeLineShell() {
  let line = $('notice-line');
  if (!line) {
    line = el('div', { class: 'notice-line', id: 'notice-line' });
    (document.querySelector('main') || document.body).prepend(line);
  }
  line.replaceChildren(el('span', { class: 'mkt', id: 'mkt' }), el('span', { class: 'notice-text', id: 'notice-text' }, noticeLine(null, null)));
}

// ---------- headline bar (issue #55): market-wide news, under the notice line on every page but the overview ----------
// The same headlines as the home page's "Market-wide news" list (tickerNews in core.js: Federal Reserve releases and
// Yahoo Finance market headlines, fresh files only, no buy or sell tips), each linked to its article and credited.
// It scrolls on wide screens and pauses on hover, keyboard focus or the Pause button. On phones and with reduced
// motion it stands still and scrolls sideways under a finger or the keyboard instead. Missing or stale file: no bar.
export async function newsBar() {
  const d = await fetchJson(CONFIG.marketNews).catch(() => null);
  const n = tickerNews(null, d, now().getTime());
  if (!n || $('newsbar')) return;
  const t = now().getTime();
  const list = live => el('ul', { class: 'nb-list', 'aria-hidden': live ? null : 'true' }, ...n.items.map(i => el('li', {},
    el('span', { class: 'nb-tag' }, i.tag),
    el('a', { href: i.link, target: '_blank', rel: 'noopener', tabindex: live ? null : '-1' }, i.title),
    el('span', { class: 'nb-src' }, `${i.source} · ${agoShort(Date.parse(i.published_utc), t)}`))));
  const btn = el('button', { class: 'nb-btn', type: 'button', 'aria-pressed': 'false' }, 'Pause');
  const bar = el('section', { class: 'newsbar', id: 'newsbar', 'aria-label': 'Market headlines, not advice' },
    el('span', { class: 'nb-lbl' }, 'Headlines, not advice'),
    el('div', { class: 'nb-viewport' }, el('div', { class: 'nb-track' }, list(true), list(false))),
    btn);
  btn.onclick = () => {
    const on = bar.classList.toggle('nb-paused');
    btn.setAttribute('aria-pressed', String(on));
    btn.textContent = on ? 'Play' : 'Pause';
  };
  const line = $('notice-line');
  line ? line.after(bar) : (document.querySelector('main') || document.body).prepend(bar);
  // About 70 pixels a second, whatever the number of headlines.
  bar.style.setProperty('--nb-dur', `${Math.max(20, Math.round(bar.querySelector('.nb-list').scrollWidth / 70))}s`);
}

// ---------- command palette ----------
let PAYLOAD = null;
export const palette = {
  extra: [],
  items() {
    const go = h => () => { location.href = link(h); };
    const out = [
      ...PAGES.map(([h, t, k, s]) => ({ group: 'Pages', label: t, sub: s, kbd: `G ${k.toUpperCase()}`, run: go(h) })),
      ...MORE.map(([h, t, s]) => ({ group: 'Pages', label: t, sub: s, run: go(h) })),
    ];
    if (PAYLOAD) {
      for (const hd of PAYLOAD.holdings) out.push({ group: 'Holdings', label: hd.symbol.replace('/', '.'), sub: hd.name, run: go(`holding.html?s=${encodeURIComponent(hd.symbol)}`) });
      for (const w of PAYLOAD.watch || []) out.push({ group: 'Sold, still priced', label: w.symbol.replace('/', '.'), sub: w.name, run: go(`holding.html?s=${encodeURIComponent(w.symbol)}`) });
      for (const m of PAYLOAD.moves || []) out.push({ group: 'Trade days', label: m.date, sub: m.legs.map(l => `${l.kind === 'exit' || l.kind === 'trim' ? 'sold' : 'bought'} ${l.symbol}`).join(', '), run: go(`moves.html?d=${m.date}`) });
    }
    out.push(
      { group: 'Actions', label: 'Change theme', sub: `now ${theme()}`, kbd: 'T', run: () => setTheme(THEMES[(THEMES.indexOf(theme()) + 1) % 3]) },
      { group: 'Actions', label: learnOn() ? 'Turn learn mode off' : 'Turn learn mode on', sub: 'plain-English explainers under terms', kbd: 'L', run: () => setLearn(!learnOn()) },
      { group: 'Actions', label: CONFIG.hideAmounts ? 'Show dollar amounts' : 'Hide dollar amounts', sub: 'percentages only (?amounts=hide)', run: () => { const p = new URLSearchParams(location.search); CONFIG.hideAmounts ? p.delete('amounts') : p.set('amounts', 'hide'); location.search = p.toString(); } },
      { group: 'Actions', label: 'Copy link to this view', sub: 'includes the current filters', run: () => copyText(location.href) },
      { group: 'Actions', label: 'Keyboard shortcuts', kbd: '?', run: () => palette.open('?') },
      ...this.extra,
    );
    return out;
  },
  open(q = '') {
    let dlg = $('cmdk');
    if (!dlg) {
      dlg = el('div', { id: 'cmdk', class: 'cmdk', role: 'dialog', 'aria-modal': 'true', 'aria-label': 'Search' });
      dlg.innerHTML = `<div class="cmdk-back"></div><div class="cmdk-box"><div class="cmdk-in"><svg viewBox="0 0 20 20" width="18" height="18" aria-hidden="true"><path d="M8.5 14.5a6 6 0 1 0 0-12 6 6 0 0 0 0 12ZM13 13l4.5 4.5" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round"/></svg>
        <input id="cmdk-q" type="text" placeholder="Jump to a holding, page or trade day…" autocomplete="off" spellcheck="false" aria-controls="cmdk-list"><kbd>Esc</kbd></div>
        <div class="cmdk-list" id="cmdk-list" role="listbox"></div><div class="cmdk-foot"><span><kbd>↑</kbd><kbd>↓</kbd> move</span><span><kbd>↵</kbd> open</span><span><kbd>G</kbd> then a letter jumps to a page</span></div></div>`;
      document.body.append(dlg);
      dlg.querySelector('.cmdk-back').onclick = () => palette.close();
      const inp = $('cmdk-q');
      inp.addEventListener('input', () => palette.draw());
      inp.addEventListener('keydown', e => {
        const opts = [...dlg.querySelectorAll('.cmdk-item')];
        let i = opts.findIndex(o => o.getAttribute('aria-selected') === 'true');
        if (e.key === 'ArrowDown' || e.key === 'ArrowUp') { e.preventDefault(); i = Math.max(0, Math.min(opts.length - 1, i + (e.key === 'ArrowDown' ? 1 : -1))); palette.sel(i); }
        else if (e.key === 'Enter') { e.preventDefault(); opts[i]?.click(); }
      });
      // Escape closes from anywhere in the dialog (a result row too), not only from the input.
      dlg.addEventListener('keydown', e => { if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); palette.close(); } });
    }
    if (!dlg.contains(document.activeElement)) palette._ret = document.activeElement;
    dlg.hidden = false;
    document.documentElement.classList.add('modal-open');
    $('cmdk-q').value = q;
    palette.draw();
    $('cmdk-q').focus();
  },
  close() {
    const d = $('cmdk');
    if (d) d.hidden = true;
    document.documentElement.classList.remove('modal-open');
    // back to where the reader was (the search button, a chart), not the top of the page
    const r = palette._ret; palette._ret = null;
    if (r && r !== document.body && r.isConnected && typeof r.focus === 'function') r.focus();
  },
  isOpen() { const d = $('cmdk'); return !!d && !d.hidden; },
  sel(i) {
    const opts = [...document.querySelectorAll('#cmdk .cmdk-item')];
    opts.forEach((o, k) => o.setAttribute('aria-selected', String(k === i)));
    opts[i]?.scrollIntoView({ block: 'nearest' });
  },
  draw() {
    const q = $('cmdk-q').value.trim().toLowerCase();
    const list = $('cmdk-list');
    list.replaceChildren();
    if (q === '?') {
      list.append(el('div', { class: 'cmdk-help' }, ...[['Ctrl K, ⌘ K or /', 'open this search'], ['G then O, P, Y, A, R, U, T, D, C, M', 'go to a page (see the list)'], ['T', 'change theme: system, light, dark'], ['L', 'learn mode'], ['← →', 'move along a focused chart'], ['Drag on a chart', 'zoom to that range; double-click or Esc resets'], ['?', 'this list']].map(([k, v]) => el('div', {}, el('kbd', {}, k), el('span', {}, v)))));
      return;
    }
    const score = it => {
      if (!q) return 1;
      const hay = `${it.label} ${it.sub || ''}`.toLowerCase();
      if (it.label.toLowerCase() === q) return 100;
      if (it.label.toLowerCase().startsWith(q)) return 50;
      if (hay.includes(q)) return 20;
      let j = 0; for (const c of hay) if (c === q[j]) j++;   // letters in order
      return j === q.length ? 5 : 0;
    };
    const items = this.items().map(it => ({ it, s: score(it) })).filter(x => x.s > 0).sort((a, b) => b.s - a.s).slice(0, 40);
    let lastG = null, n = 0;
    for (const { it } of (q ? items : items.sort((a, b) => 0))) {
      if (it.group !== lastG) { list.append(el('div', { class: 'cmdk-g' }, it.group)); lastG = it.group; }
      const row = el('button', { class: 'cmdk-item', type: 'button', role: 'option', 'aria-selected': String(n === 0) },
        el('b', {}, it.label), it.sub ? el('span', {}, it.sub) : null, it.kbd ? el('kbd', {}, it.kbd) : null);
      row.onclick = () => { palette.close(); it.run(); };
      row.onmousemove = () => palette.sel([...list.querySelectorAll('.cmdk-item')].indexOf(row));
      list.append(row);
      n++;
    }
    if (!n) list.append(el('div', { class: 'cmdk-empty' }, 'Nothing matches. Try a ticker such as NVDA, or a page name.'));
  },
};
function installKeys() {
  let g = 0;
  addEventListener('keydown', e => {
    const typing = /^(INPUT|TEXTAREA|SELECT)$/.test(e.target.tagName) || e.target.isContentEditable;
    if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'k') { e.preventDefault(); palette.isOpen() ? palette.close() : palette.open(); return; }
    // The search dialog is modal: page shortcuts (t, l, g, /) must not act behind it.
    if (typing || e.metaKey || e.ctrlKey || e.altKey || palette.isOpen()) return;
    if (Date.now() - g < 1200) {
      g = 0;
      const p = PAGES.find(x => x[2] === e.key.toLowerCase());
      if (p) { e.preventDefault(); location.href = link(p[0]); }
      return;
    }
    if (e.key === '/') { e.preventDefault(); palette.open(); }
    else if (e.key === '?') { e.preventDefault(); palette.open('?'); }
    else if (e.key === 'g') g = Date.now();
    else if (e.key === 't') setTheme(THEMES[(THEMES.indexOf(theme()) + 1) % 3]);
    else if (e.key === 'l') setLearn(!learnOn());
  });
}
export async function copyText(s) {
  try { await navigator.clipboard.writeText(s); toast('Link copied'); } catch { prompt('Copy this link', s); }
}
export function toast(msg) {
  let t = $('toast');
  if (!t) { t = el('div', { id: 'toast', class: 'toast', role: 'status' }); document.body.append(t); }
  t.textContent = msg; t.classList.add('on');
  clearTimeout(t._h); t._h = setTimeout(() => t.classList.remove('on'), 1800);
}

// Run a page's sections one at a time: one that throws (or rejects) must not blank the sections after
// it. The error still goes to the console, where tools/screens.py and the checks catch it.
export function sections(...fns) {
  for (const f of fns) {
    try { const r = f(); if (r && typeof r.catch === 'function') r.catch(e => console.error(e)); } catch (e) { console.error(e); }
  }
}

// ---------- data ----------
// Loads the payload, applies ?amounts=hide, and returns it. Pages call render() again after refresh().
export async function loadPayload() {
  const p = await fetchJson(CONFIG.data);
  if (CONFIG.hideAmounts && p.amounts === 'shown') p.amounts = 'shown-hidden';
  PAYLOAD = p;
  return p;
}
export const dollarsShown = p => p.amounts === 'shown';
export const computeBase = p => (p.amounts === 'shown-hidden' ? { ...p, amounts: 'shown' } : p);
// Saved daily closes for one symbol (web/data/history), cached per page.
const histCache = new Map();
export function history(sym) {
  const k = sym.replace('/', '-');
  if (!histCache.has(k)) histCache.set(k, fetchJson(`data/history/${k}.json`).catch(() => null));
  return histCache.get(k);
}
export async function histories(syms) {
  const out = {};
  await Promise.all(syms.map(async s => { out[s] = await history(s); }));
  return out;
}

export async function refresh(p) {
  try {
    if (!p.live_quotes_url) return false;
    const snap = await fetchJson(p.live_quotes_url);
    // On Pages, the API has raw snapshots. A later build can settle an auction at
    // the same trade time, so take its prices, trades and history together.
    if (!snap.meta && snap.collected_at_utc) {
      if (!(Date.parse(snap.collected_at_utc) > Date.parse(p.quotes.collected_at_utc))) return false;
      const fresh = await fetchJson(CONFIG.data);
      if (fresh.schema !== p.schema || !fresh.holdings?.length ||
          !fresh.holdings.every(h => fresh.quotes.items.some(q => q.symbol === h.symbol && q.price > 0 && q.previous_close > 0)) ||
          !(Date.parse(fresh.quotes.collected_at_utc) > Date.parse(p.quotes.collected_at_utc)) ||
          !(newestQuote(fresh.quotes.items) >= newestQuote(p.quotes.items))) return false;
      if (CONFIG.hideAmounts && fresh.amounts === 'shown') fresh.amounts = 'shown-hidden';
      Object.assign(p, fresh);
      histCache.clear();
      return true;
    }
    if (!mergeQuotes(p, snap)) return false;
    for (const w of p.watch || []) { const q = snap.quotes.find(x => x.symbol === w.symbol); if (q) { w.price = q.price; w.previous_close = q.previous_close; } }
    return true;
  } catch { return false; }
}

// The line under the bar: market state, then the required notice (always), then how old the
// prices are; an alarm banner (which repeats the notice) only when it is needed.
export function renderStatus(p) {
  const delay = p.quotes.meta?.delay_minutes || 0;
  const st = seenStatus(marketStatus(now(), p.calendar), p.quotes.items, now(), delay);
  const fr = freshness(p.quotes.items, st, now(), delay);
  const n = priceNotice(fr, st);
  if (!$('notice-text')) noticeLineShell();
  $('notice-line').className = `notice-line ${n.tone === 'note' ? 'note' : ''}`;
  $('mkt').className = `mkt ${st.state}`;
  $('mkt').textContent = st.holiday ? 'Market holiday' : STATUS_LABEL[st.state];
  $('notice-text').textContent = noticeLine(p, n);
  const a = $('alarm');
  if (a) { a.hidden = n.tone !== 'alarm'; a.textContent = alarmText(p, n); }
  return { st, fr, n };
}

export function footer(p, extra = []) {
  const src = p.quotes.meta?.attribution || [...new Set(p.quotes.items.map(q => q.provider))].join(', ');
  const f = el('footer', { class: 'site' }, el('div', { class: 'wrap' },
    el('p', {}, p.disclosure),
    ...extra,
    el('p', {}, `Prices: ${src}. Saved prices, not a live feed. Educational display, not investment advice. Past results do not predict future ones.`),
    el('p', { class: 'flinks' }, el('a', { href: link('methods.html') }, 'Methods and sources'), ' · ', el('a', { href: 'feed.xml' }, 'Trade-day feed (Atom)'), ' · ',
      el('a', { href: link('report.html') }, 'Monthly report'), ' · ', el('a', { href: link('tv.html') }, 'Cafe TV'), ' · ',
      el('button', { type: 'button', class: 'linkbtn', id: 'keys-btn' }, 'Keyboard shortcuts'))));
  document.body.append(f);
  f.querySelector('#keys-btn').onclick = () => palette.open('?');
  applyLearn(document);
}

// Segmented control: [{v, label}] -> buttons with aria-pressed; onChange(v).
export function segmented(host, options, value, onChange, label) {
  host.classList.add('seg');
  host.setAttribute('role', 'group');
  if (label) host.setAttribute('aria-label', label);
  host.replaceChildren(...options.map(o => {
    const b = el('button', { type: 'button', 'aria-pressed': String(o.v === value), 'data-v': o.v, title: o.title || null }, o.label);
    b.onclick = () => { host.querySelectorAll('button').forEach(x => x.setAttribute('aria-pressed', String(x === b))); onChange(o.v); };
    return b;
  }));
}
// Toggle chips (multi-select): [{v, label, cls}] -> checkbox-like buttons.
export function chips(host, options, selected, onChange, label) {
  host.classList.add('chips');
  host.setAttribute('role', 'group');
  if (label) host.setAttribute('aria-label', label);
  const sel = new Set(selected);
  // Drawn again with the same chips (a page redraws after every toggle): update them in place. Replacing the
  // buttons lost the keyboard focus and left a chip's card (o.tip) pointing at a button no longer on the page.
  const sig = JSON.stringify(options.map(o => [o.v, o.label, o.cls || '', o.tip || '']));
  if (host.dataset.chips === sig && host.children.length === options.length) {
    [...host.children].forEach((b, i) => {
      const o = options[i];
      b.setAttribute('aria-pressed', String(sel.has(o.v)));
      b.onclick = () => { sel.has(o.v) ? sel.delete(o.v) : sel.add(o.v); b.setAttribute('aria-pressed', String(sel.has(o.v))); onChange([...sel]); };
    });
    return;
  }
  host.dataset.chips = sig;
  // o.tip: a short card (web/cards.js) on hover, focus and tap; a tap also toggles the chip (issue #100)
  host.replaceChildren(...options.map(o => {
    const b = el('button', { type: 'button', class: 'chip', 'aria-pressed': String(sel.has(o.v)), title: o.title || null, 'data-tip': o.tip || null }, o.cls ? el('i', { class: `ck ${o.cls}` }) : null, o.label);
    b.onclick = () => { sel.has(o.v) ? sel.delete(o.v) : sel.add(o.v); b.setAttribute('aria-pressed', String(sel.has(o.v))); onChange([...sel]); };
    return b;
  }));
}

// ---------- sortable tables (issue #94) ----------
// One way to sort every long table. Click a column: numbers biggest first, text A to Z; click again to flip.
// The choice is kept in the address (?<id>sort= and <id>dir=), so a shared link opens sorted the same way.
//   cols: [{ k, label, cls?, text?: true (sorts A to Z first), sort?: false }]
//   get(row, k): the cell's value; null or undefined is a blank and sorts last either way (core.js sortRows)
//   def: the column sorted when the address names none; null keeps the table's own order until a click
const plainText = h => String(h).replace(/<[^>]*>/g, '').replace(/&amp;/g, '&');
export function sortable({ id, cols, get, def = null, defDir = -1, tie, onChange }) {
  const pk = `${id}sort`, pd = `${id}dir`;
  const ok = k => cols.some(c => c.k === k && c.sort !== false);
  let key = state.get(pk, def ?? ''), dirn = Number(state.get(pd, String(defDir)));
  if (!ok(key)) key = def ?? '';
  if (dirn !== 1 && dirn !== -1) dirn = defDir;
  const api = {
    get key() { return key; },
    get dir() { return dirn; },
    rows: rows => (key ? sortRows(rows, r => get(r, key), dirn, tie) : rows),
    head: () => `<tr>${cols.map(c => {
      const on = c.sort !== false && key === c.k;
      return `<th scope="col" class="${c.cls || ''}"${on ? ` aria-sort="${dirn > 0 ? 'ascending' : 'descending'}"` : ''}>${c.sort === false ? c.label
        : `<button type="button" data-k="${c.k}">${c.label}${on ? (dirn > 0 ? ' ↑' : ' ↓') : ''}</button>`}</th>`;
    }).join('')}</tr>`,
    bind(table) { table.querySelectorAll('thead th button[data-k]').forEach(b => { b.onclick = () => api.pick(b.dataset.k); }); },
    pick(k, d) {
      if (!ok(k)) return;
      dirn = d ?? (key === k ? -dirn : cols.find(c => c.k === k)?.text ? 1 : -1);
      key = k;
      state.set({ [pk]: key, [pd]: String(dirn) });
      onChange();
    },
  };
  return api;
}
// The same choice as a small menu, for a list with no column headers (the holdings list on a phone).
// cols as above; pick(k, dir?) is the table's own pick.
export function sortMenu(host, cols, key, dirn, pick) {
  const opts = cols.filter(c => c.sort !== false);
  const cur = opts.find(c => c.k === key);
  const order = cur?.text ? (dirn > 0 ? 'A to Z' : 'Z to A') : (dirn > 0 ? 'Smallest first' : 'Largest first');
  host.innerHTML = `<label class="sortmenu"><span class="ctl-lab">Sort by</span><select>${opts.map(c =>
    `<option value="${c.k}"${c.k === key ? ' selected' : ''}>${plainText(c.label).replace(/[<>"]/g, '')}</option>`).join('')}</select></label>
    <button type="button" class="chip sortdir" aria-label="Order: ${order}. Reverse the order">${dirn > 0 ? '↑' : '↓'} ${order}</button>`;
  host.querySelector('select').onchange = e => pick(e.target.value);
  host.querySelector('.sortdir').onclick = () => pick(key, -dirn);
}

// Sticky column headers (issue #94): mark each table that fits its card, so CSS can let its header stick.
// Runs again when the window changes width and when a page redraws a table.
function markFittingTables() {
  const bar = document.querySelector('.topbar');
  document.documentElement.style.setProperty('--bar-h', `${bar ? bar.offsetHeight : 0}px`);
  document.querySelectorAll('.tbl-wrap').forEach(w => {
    const t = w.querySelector(':scope > table');
    w.classList.toggle('fits', !!t && t.offsetWidth > 0 && t.scrollWidth <= w.clientWidth + 1);
  });
}
let fitQueued = false;
const queueFit = () => { if (fitQueued) return; fitQueued = true; requestAnimationFrame(() => { fitQueued = false; markFittingTables(); }); };
if (typeof window !== 'undefined' && typeof document !== 'undefined') {
  addEventListener('resize', queueFit);
  addEventListener('load', queueFit);
  new MutationObserver(ms => { if (ms.some(m => [...m.addedNodes].some(n => n.nodeType === 1 && (n.matches?.('table, tr, thead, tbody') || n.querySelector?.('table'))))) queueFit(); })
    .observe(document.documentElement, { childList: true, subtree: true });
}

// ---------- the one sentence a card leads with (issue #93) ----------
// say(anything inside the card, html): puts (or replaces) a <p class="say"> under the card's heading. Empty html hides it.
// The sentence is built from the same figures the card shows, so a member can say it out loud and point at the proof.
export function say(inside, html) {
  const card = inside?.closest?.('.card') || inside;
  if (!card) return;
  const head = card.querySelector(':scope > .head');
  let p = head ? (head.nextElementSibling?.matches('p.say') ? head.nextElementSibling : null) : (card.firstElementChild?.matches('p.say') ? card.firstElementChild : null);
  if (!p) {
    p = el('p', { class: 'say' });
    if (head) head.after(p); else card.prepend(p);
  }
  p.innerHTML = html || '';
  p.hidden = !html;
}
