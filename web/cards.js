// Hover cards and (i) popovers for the web pages: one card, shown the same way everywhere.
//
//   - A glossary term (<span data-learn="beta">), or any element with data-tip (rating bars, calendar
//     events, the EST tag), shows a short card: on hover with a mouse, on focus from the keyboard, and on a
//     tap on a phone or iPad, where a hover-only `title` never shows. A `title` on those elements is moved
//     into data-tip the first time they are reached, so the browser's own tooltip does not double it.
//   - A method or source note (<p class="note method">) folds into an (i) button in its card's heading. The
//     button opens the note's current text, links included, and the note itself stays in the page for print
//     and for the Methods page. The full method text lives on methods.html.
//
// A link with a card (a calendar event) opens its card on the first tap and follows the link on the second.
// Escape, a tap elsewhere or scrolling the card's target away closes the card.
import { GLOSSARY } from './site.js';

const TIP_SEL = '[data-learn], [data-tip], .rat[title], .ev[title], .est[title], .term[title]';
let card = null, anchor = null, pinned = false, lastPointer = 'mouse', hideTimer = 0;

function el(tag, cls, text) { const n = document.createElement(tag); if (cls) n.className = cls; if (text !== undefined) n.textContent = text; return n; }

function ensureCard() {
  if (card) return card;
  card = el('div', 'hovercard');
  card.id = 'hovercard';
  card.setAttribute('role', 'tooltip');
  card.hidden = true;
  card.addEventListener('pointerenter', () => clearTimeout(hideTimer));
  card.addEventListener('pointerleave', e => { if (e.pointerType === 'mouse' && !pinned) hideSoon(); });
  document.body.append(card);
  return card;
}

// What a target's card says: [title, body (text), html (trusted page HTML for method notes)]
function content(n) {
  if (n.classList.contains('info')) {
    const note = document.getElementById(n.getAttribute('aria-controls'));
    return [n.dataset.title || 'How this is worked out', '', note ? note.innerHTML : ''];
  }
  const g = n.dataset.learn && GLOSSARY[n.dataset.learn];
  if (g) return [g[0], g[1], ''];
  if (n.hasAttribute('title')) { n.dataset.tip = n.getAttribute('title'); n.removeAttribute('title'); }
  const t = n.dataset.tip || '';
  const i = t.indexOf(': ');
  return i > 0 && i < 40 && n.dataset.tipSplit !== 'no' ? [t.slice(0, i), t.slice(i + 2), ''] : ['', t, ''];
}

function place(n) {
  const r = n.getBoundingClientRect(), vw = document.documentElement.clientWidth, vh = innerHeight;
  card.style.left = '0px'; card.style.top = '0px';
  const cw = card.offsetWidth, ch = card.offsetHeight;
  let left = Math.min(Math.max(8, r.left + r.width / 2 - cw / 2), vw - cw - 8);
  let top = r.bottom + 8;
  if (top + ch > vh - 8 && r.top - ch - 8 > 8) top = r.top - ch - 8;   // no room below: go above
  card.style.left = `${Math.round(left)}px`;
  card.style.top = `${Math.round(Math.max(8, top))}px`;
}

export function showCard(n, { pin = false } = {}) {
  clearTimeout(hideTimer);
  ensureCard();
  const [title, body, html] = content(n);
  if (!title && !body && !html) return;
  card.replaceChildren();
  if (title) card.append(el('div', 'hc-t', title));
  if (body) card.append(el('div', 'hc-b', body));
  if (html) { const b = el('div', 'hc-b hc-html'); b.innerHTML = html; card.append(b); }
  card.classList.toggle('wide', !!html);
  card.hidden = false;
  if (anchor && anchor !== n) anchor.removeAttribute('aria-describedby');
  anchor = n; pinned = pin;
  if (!n.classList.contains('info')) n.setAttribute('aria-describedby', 'hovercard');
  else n.setAttribute('aria-expanded', 'true');
  place(n);
}
export function hideCard() {
  clearTimeout(hideTimer);
  if (!card || card.hidden) return;
  card.hidden = true; pinned = false;
  if (anchor) { anchor.removeAttribute('aria-describedby'); if (anchor.classList.contains('info')) anchor.setAttribute('aria-expanded', 'false'); }
  anchor = null;
}
function hideSoon() { clearTimeout(hideTimer); hideTimer = setTimeout(hideCard, 140); }

const targetOf = e => e.target instanceof Element ? e.target.closest(`${TIP_SEL}, button.info`) : null;

// Notes marked as method or source text fold into an (i) button beside their card's heading.
export function foldMethods(root = document) {
  root.querySelectorAll('.note.method').forEach((note, k) => {
    if (note.dataset.folded) return;
    if (!note.id) note.id = `method-${Math.random().toString(36).slice(2, 8)}`;
    const box = note.closest('.card, section') || note.parentElement;
    const head = box.querySelector('.head, .sec-h') || (box.previousElementSibling?.matches?.('.sec-h') ? box.previousElementSibling : null);
    const btn = el('button', 'info', 'i');
    btn.type = 'button';
    btn.setAttribute('aria-label', note.dataset.label || 'How this is worked out, and the sources');
    btn.setAttribute('aria-controls', note.id);
    btn.setAttribute('aria-expanded', 'false');
    if (note.dataset.label) btn.dataset.title = note.dataset.label;
    const h = head?.querySelector('h2, h3');
    // a redrawn note replaces the old one: its button is reused rather than a second (i) added
    const old = (h || head)?.querySelector?.('button.info');
    if (old && !document.getElementById(old.getAttribute('aria-controls'))) { old.setAttribute('aria-controls', note.id); note.dataset.folded = '1'; return; }
    if (h) h.append(btn); else if (head) head.prepend(btn); else note.before(btn);
    note.dataset.folded = '1';
  });
}

export function installCards() {
  if (installCards.done) return;
  installCards.done = true;
  document.addEventListener('pointerover', e => {
    if (e.pointerType !== 'mouse') return;
    const n = targetOf(e);
    if (n) { if (n !== anchor || card?.hidden) showCard(n); else clearTimeout(hideTimer); }
  });
  document.addEventListener('pointerout', e => {
    if (e.pointerType !== 'mouse' || pinned) return;
    const n = targetOf(e);
    if (n && n === anchor && !(e.relatedTarget instanceof Node && (n.contains(e.relatedTarget) || card?.contains(e.relatedTarget)))) hideSoon();
  });
  document.addEventListener('pointerdown', e => {
    lastPointer = e.pointerType || 'mouse';
    if (card && !card.hidden && !card.contains(e.target) && !(anchor && anchor.contains(e.target))) hideCard();
  }, true);
  // a tap (or a click on an (i) button) opens and pins the card; a second tap on a link follows it
  document.addEventListener('click', e => {
    const n = targetOf(e);
    if (!n) return;
    const isInfo = n.classList.contains('info');
    if (!isInfo && lastPointer === 'mouse') return;     // a mouse already sees the card on hover
    if (n.matches('a[href]') && anchor === n && !card.hidden) return;   // second tap: follow the link
    e.preventDefault();
    if (anchor === n && !card.hidden && pinned) hideCard(); else showCard(n, { pin: true });
  });
  document.addEventListener('focusin', e => { const n = targetOf(e); if (n && !n.classList.contains('info')) showCard(n); });
  document.addEventListener('focusout', e => { const n = targetOf(e); if (n && n === anchor && !pinned) hideCard(); });
  document.addEventListener('keydown', e => { if (e.key === 'Escape' && card && !card.hidden) { const a = anchor; hideCard(); a?.focus?.(); } });
  addEventListener('scroll', () => { if (anchor && card && !card.hidden) place(anchor); }, { passive: true });
  addEventListener('resize', () => hideCard());
  // terms are reachable from the keyboard, and their title moves into the card
  const prep = root => root.querySelectorAll?.(TIP_SEL).forEach(n => {
    if (n.hasAttribute('title')) { n.dataset.tip = n.getAttribute('title'); n.removeAttribute('title'); }
    if (!n.matches('a, button, [tabindex]')) n.setAttribute('tabindex', '0');
  });
  prep(document);
  foldMethods(document);
  new MutationObserver(ms => { for (const m of ms) for (const a of m.addedNodes) if (a.nodeType === 1 && !a.closest('.ctip, .hovercard')) { prep(a.parentElement || a); foldMethods(a.parentElement || a); } })
    .observe(document.body, { childList: true, subtree: true });
}
