// Interactive charts for the web pages. Plain SVG + DOM, no library. Every chart:
//   - is drawn at its container's real width (text stays its CSS size) and redraws on resize;
//   - has a hover/tap layer (crosshair + one tooltip listing every series on time charts; per-mark tooltips
//     elsewhere) and the same readout from the keyboard (focus the chart, then arrow keys);
//   - takes its colours from CSS classes (site.css: .s-club, .s-spy, ...), so light and dark both work.
// Labels go into the DOM with textContent, never as HTML.
import { fmtShortDate } from './core.js';

const NS = 'http://www.w3.org/2000/svg';
const r1 = x => Math.round(x * 10) / 10;
export const reduceMotion = () => typeof matchMedia === 'function' && matchMedia('(prefers-reduced-motion: reduce)').matches;

export function svgEl(tag, attrs = {}, text) {
  const n = document.createElementNS(NS, tag);
  for (const [k, v] of Object.entries(attrs)) if (v !== null && v !== undefined && v !== false) n.setAttribute(k, v);
  if (text !== undefined) n.textContent = text;
  return n;
}
function h(tag, cls, text) {
  const n = document.createElement(tag);
  if (cls) n.className = cls;
  if (text !== undefined) n.textContent = text;
  return n;
}

// "Nice" axis ticks covering [lo, hi] with about `n` steps.
export function niceTicks(lo, hi, n = 4) {
  if (!(hi > lo)) { const d = Math.abs(hi) * 0.01 || 1; lo -= d; hi += d; }
  const raw = (hi - lo) / n, mag = 10 ** Math.floor(Math.log10(raw));
  const step = [1, 2, 2.5, 5, 10].map(k => k * mag).find(k => k >= raw);
  const out = [];
  for (let v = Math.ceil(lo / step - 1e-9) * step; v <= hi + 1e-9; v += step) out.push(Math.abs(v) < step * 1e-9 ? 0 : v);
  return { ticks: out, step };
}

// Date ticks for [t0, t1]: days for a week or two, Mondays for a few months, else month starts.
export function timeTicks(t0, t1, maxTicks = 6) {
  const span = (t1 - t0) / 864e5;
  const out = [];
  const d = new Date(t0); d.setUTCHours(12, 0, 0, 0);
  if (span <= 12) {
    for (; d.getTime() <= t1; d.setUTCDate(d.getUTCDate() + 1)) if (d.getUTCDay() % 6 && d.getTime() >= t0) out.push(d.getTime());
  } else if (span <= 80) {
    while (d.getUTCDay() !== 1) d.setUTCDate(d.getUTCDate() + 1);
    for (; d.getTime() <= t1; d.setUTCDate(d.getUTCDate() + 7)) out.push(d.getTime());
  } else {
    d.setUTCDate(1);
    for (d.setUTCMonth(d.getUTCMonth() + 1); d.getTime() <= t1; d.setUTCMonth(d.getUTCMonth() + 1)) out.push(d.getTime());
  }
  const every = Math.ceil(out.length / maxTicks);
  return out.filter((_, i) => i % every === 0);
}
const monthFmt = t => new Intl.DateTimeFormat('en-US', { timeZone: 'UTC', month: 'short' }).format(t);

// Chart height for a width: `phone` below 560px, otherwise grows with the width (30% of it) from `base` up to
// 1.5 x base, so a chart in a wide card keeps its shape instead of turning into a flat strip.
export const fitHeight = (phone, base) => w => (w < 560 ? phone : Math.round(Math.max(base, Math.min(base * 1.5, w * 0.3))));

// ---------- one tooltip element per chart ----------
function tipFor(host) {
  let tip = host.querySelector(':scope > .ctip');
  if (!tip) { tip = h('div', 'ctip'); tip.setAttribute('role', 'status'); tip.hidden = true; host.append(tip); }
  return tip;
}
// rows: [{key?: cls, label, value, strong?}], title: string
export function fillTip(tip, title, rows, note) {
  tip.replaceChildren();
  if (title) tip.append(h('div', 'ct-t', title));
  for (const r of rows) {
    const row = h('div', 'ct-r');
    // Always fill the swatch column: .ct-r reserves 14px for it, and a row without its cell put the
    // value in that 14px track, printing it over the label (treemap, bars, heatmap, scatter tooltips).
    row.append(h('i', r.key ? `ct-k ${r.key}` : 'ct-k none'));
    row.append(h('b', r.cls || '', r.value), h('span', '', r.label));
    tip.append(row);
  }
  if (note) tip.append(h('div', 'ct-n', note));
}
// x, y: the point to sit beside (above it when there is room). yBelow: where to go when there is no room
// above (defaults to y), so a card for a big mark never covers the mark.
export function placeTip(tip, host, x, y, yBelow = y) {
  tip.hidden = false;
  const W = host.clientWidth, tw = tip.offsetWidth, th = tip.offsetHeight;
  let left = x + 14, top = y - th - 12;
  if (left + tw > W) left = x - tw - 14;
  if (left < 0) left = Math.max(0, Math.min(W - tw, x - tw / 2));
  // Inside a scroll box (the heatmap) the card must stay inside the chart, or the box clips it. Elsewhere it
  // may rise above a short chart (three bars) as long as it stays on screen, so it never covers the mark.
  const boxed = !!host.closest('.heat-wrap, .tbl-wrap');
  const screenTop = host.getBoundingClientRect().top;
  const H = host.clientHeight;
  if (boxed ? top < 0 : screenTop + top < 4) top = yBelow + 14;
  // and the bottom: a tall tooltip near the foot of the chart stays inside the chart box, unless that would
  // put it back over the mark, when it goes above instead
  if (H && top + th > H) {
    const clamped = Math.max(0, H - th);
    top = !boxed && clamped < yBelow && clamped + th > y && screenTop + y - th - 12 >= 4 ? y - th - 12 : clamped;
  }
  tip.style.transform = `translate(${Math.round(left)}px, ${Math.round(top)}px)`;
}
// Enter or Space on a focused mark does what a click does (follow its link, toggle it): SVG marks are
// not buttons, so the keyboard got the tooltip but could not act on it.
export function keyActivate(node) {
  if (node._keyAct) return;
  node._keyAct = true;
  node.addEventListener('keydown', e => {
    if (e.key !== 'Enter' && e.key !== ' ') return;
    e.preventDefault();
    node.dispatchEvent(new MouseEvent('click', { bubbles: true }));
  });
}
// A mark that links somewhere: reachable with Tab, named, and opened with Enter or Space.
export function markLink(node, href, label) {
  node.setAttribute('tabindex', '0');
  node.setAttribute('role', 'link');
  if (label && !node.getAttribute('aria-label')) node.setAttribute('aria-label', label);
  node.addEventListener('click', () => { location.href = href; });
  keyActivate(node);
}
// ---------- touch: a tap shows the card and keeps it ----------
// A phone fires pointerleave right after every tap, so hiding on pointerleave (right for a mouse)
// flashed the card away before it could be read. For touch and pen, the card stays until a tap
// somewhere else on the page or Escape. Mouse behaviour is unchanged.
const pinned = new Map();   // host -> hide function of the card a tap left open
const isMouse = e => !e || !e.pointerType || e.pointerType === 'mouse';
function pin(host, hide) { pinned.set(host, hide); installDismiss(); }
function installDismiss() {
  if (installDismiss.done) return;
  installDismiss.done = true;
  addEventListener('pointerdown', e => {
    for (const [host, hide] of [...pinned]) if (!host.contains(e.target)) { pinned.delete(host); hide(); }
  }, true);
  addEventListener('keydown', e => {
    if (e.key !== 'Escape') return;
    for (const [host, hide] of [...pinned]) { pinned.delete(host); hide(); }
  });
}

// Attach a per-mark tooltip: hover, focus and tap show it.
export function markTip(host, node, build) {
  const tip = tipFor(host);
  node.setAttribute('tabindex', '0');
  keyActivate(node);
  const show = e => {
    build(tip);
    const hb = host.getBoundingClientRect();
    // A mouse gets the card beside the pointer (0 at the window's left edge is a real position). A finger
    // or the keyboard gets it above the mark (or below it when there is no room), centred, so it never sits
    // on the dot or box that was tapped.
    if (e && isMouse(e) && typeof e.clientX === 'number') { placeTip(tip, host, e.clientX - hb.left, e.clientY - hb.top); }
    else {
      const b = (node.querySelector?.('.dot, .bar, rect:not(.hit)') || node).getBoundingClientRect();
      tip.hidden = false;
      const cx = b.left + b.width / 2 - hb.left;
      placeTip(tip, host, cx - tip.offsetWidth / 2 - 14, b.top - hb.top, b.bottom - hb.top);
    }
    node.classList.add('hot');
  };
  const hide = () => { tip.hidden = true; node.classList.remove('hot'); };
  node.addEventListener('pointermove', show);
  node.addEventListener('pointerenter', show);
  // a tap: show this mark's card and keep it (another mark's card in the same chart replaces it)
  node.addEventListener('pointerdown', e => {
    if (isMouse(e)) return;
    const prev = pinned.get(host);
    if (prev && prev !== hide) prev();
    show(e); pin(host, hide);
  });
  node.addEventListener('pointerleave', e => { if (isMouse(e)) hide(); });
  node.addEventListener('focus', () => show());
  node.addEventListener('blur', () => { if (pinned.get(host) !== hide) hide(); });
}

// ---------- time chart ----------
// opts: {
//   series: [{ id, name, cls, points: [{t, y}], dash?, area?, width?, hidden? }],
//   bands: [{ cls, points: [{t, lo, hi}] }]            shaded ranges (projection cone)
//   markers: [{ t, y?, series?, kind: 'buy'|'sell'|'div'|'note', label, sub? }]
//   steps: [{ t, y }]                                     average-cost staircase
//   base: number | null                                   dashed reference line (0% or $100)
//   yFmt, tipFmt, height, padR, zoom: true, onZoom(t0, t1) | null, endLabels: true, xMin, xMax
//   ariaLabel, tipNote(t) -> string, tipExtra(t) -> rows
//   onPick(t): open the day at time t (a point's time). A mouse click that is not a drag, Enter on the
//     focused chart, or a second tap on the same day on a phone calls it. A mouse click waits a moment,
//     so a double-click still resets the zoom instead of leaving the page.
// }
export function timeChart(host, opts) {
  host.classList.add('chost');
  const state = { zoom: null };
  const draw = () => render(host, opts, state);
  draw();
  watchWidth(host, draw);
  return { redraw: draw, setZoom(z) { state.zoom = z; draw(); }, state };
}

function watchWidth(host, fn) {
  if (host._ro) host._ro.disconnect();
  let w = host.clientWidth;
  if (typeof ResizeObserver === 'function') {
    host._ro = new ResizeObserver(() => { if (Math.abs(host.clientWidth - w) > 2) { w = host.clientWidth; fn(); } });
    host._ro.observe(host);
  }
}

function render(host, o, state) {
  // a day the user clicked opens after a short wait (so a double-click can reset the zoom). The timer lives on
  // the host, so a redraw, a zoom, Escape or the next press cancels it.
  const cancelPick = () => { clearTimeout(host._pickTimer); host._pickTimer = 0; };
  cancelPick();
  const W = Math.max(280, host.clientWidth || 600), narrow = W < 560;
  const H = o.height ? (typeof o.height === 'function' ? o.height(W) : o.height) : fitHeight(240, 320)(W);
  const font = narrow ? 11 : 12;
  const padL = 4, padT = 14, padB = 26;
  const visible = o.series.filter(s => !s.hidden && s.points.length);
  const z = state.zoom;
  const inX = p => !z || (p.t >= z[0] && p.t <= z[1]);
  const vis = visible.map(s => ({ ...s, pts: s.points.filter(p => Number.isFinite(p.y) && inX(p)) })).filter(s => s.pts.length);
  const bands = (o.bands || []).map(b => ({ ...b, pts: b.points.filter(inX) }));
  const allT = vis.flatMap(s => s.pts.map(p => p.t)).concat(bands.flatMap(b => b.pts.map(p => p.t)));
  host.querySelectorAll(':scope > svg, :scope > .zoomreset').forEach(n => n.remove());
  if (!allT.length) { const s = svgEl('svg', { viewBox: `0 0 ${W} 60`, class: 'ichart' }); s.append(svgEl('text', { x: 0, y: 30, class: 'axis' }, 'No data in this range.')); host.prepend(s); return; }
  const t0 = o.xMin && !z ? Math.min(o.xMin, ...allT) : Math.min(...allT), t1 = o.xMax && !z ? Math.max(o.xMax, ...allT) : Math.max(...allT);
  // a marker shows only inside the plotted dates: one before the range (or after it) would land outside the plot
  const marks = (o.markers || []).filter(m => inX(m) && m.t >= t0 && m.t <= t1);
  const ys = vis.flatMap(s => s.pts.map(p => p.y)).concat(bands.flatMap(b => b.pts.flatMap(p => [p.lo, p.hi])))
    .concat((o.steps || []).filter(p => p.y !== null && inX(p)).map(p => p.y))
    .concat(marks.filter(m => Number.isFinite(m.y)).map(m => m.y));
  if (o.base !== null && o.base !== undefined) ys.push(o.base);
  let lo = Math.min(...ys), hi = Math.max(...ys);
  const span = hi - lo || Math.abs(hi) * 0.02 || 1;
  lo -= span * 0.08; hi += span * 0.08;
  const { ticks } = niceTicks(lo, hi, narrow ? 3 : 4);
  lo = Math.min(lo, ticks[0]); hi = Math.max(hi, ticks.at(-1));
  const endLabels = o.endLabels !== false;
  const padR = o.padR ?? (endLabels ? (narrow ? 64 : 92) : 8);
  const X = t => padL + ((t - t0) / (t1 - t0 || 1)) * (W - padL - padR);
  const Y = v => padT + (1 - (v - lo) / (hi - lo)) * (H - padT - padB);
  const svg = svgEl('svg', { viewBox: `0 0 ${W} ${H}`, width: W, height: H, class: 'ichart', role: 'img', tabindex: '0',
    'aria-label': o.ariaLabel || vis.map(s => `${s.name} ${o.yFmt(s.pts.at(-1).y)}`).join(', ') });
  const g = (cls) => { const n = svgEl('g', { class: cls }); svg.append(n); return n; };
  const grid = g('grid-g');
  for (const v of ticks) {
    grid.append(svgEl('line', { class: 'grid', x1: padL, x2: W - padR + 8, y1: r1(Y(v)), y2: r1(Y(v)) }));
    grid.append(svgEl('text', { class: 'axis', x: padL, y: r1(Y(v) - 5), 'font-size': font }, o.yFmt(v)));
  }
  if (o.base !== null && o.base !== undefined) grid.append(svgEl('line', { class: 'baseline', x1: padL, x2: W - padR + 8, y1: r1(Y(o.base)), y2: r1(Y(o.base)) }));
  // x ticks
  const tt = timeTicks(t0, t1, narrow ? 4 : 7);
  const span2 = (t1 - t0) / 864e5;
  let lastX = -1e9;
  for (const t of tt) {
    const x = X(t);
    if (x - lastX < (narrow ? 44 : 56) || x > W - padR - 10) continue;
    lastX = x;
    grid.append(svgEl('line', { class: 'tick', x1: r1(x), x2: r1(x), y1: H - padB, y2: H - padB + 4 }));
    grid.append(svgEl('text', { class: 'axis', x: r1(x), y: H - 8, 'text-anchor': 'middle', 'font-size': font }, span2 > 80 ? monthFmt(t) : fmtShortDate(t)));
  }
  // bands
  for (const b of bands) {
    if (b.pts.length < 2) continue;
    const top = b.pts.map((p, i) => `${i ? 'L' : 'M'}${r1(X(p.t))} ${r1(Y(p.hi))}`).join('');
    const bot = [...b.pts].reverse().map(p => `L${r1(X(p.t))} ${r1(Y(p.lo))}`).join('');
    svg.append(svgEl('path', { class: `band ${b.cls}`, d: `${top}${bot}Z` }));
  }
  // average-cost staircase
  if (o.steps?.length) {
    const pts = o.steps.filter(p => p.y !== null);
    let d = '';
    pts.forEach((p, i) => {
      const xa = Math.max(padL, X(Math.max(p.t, t0))), xb = pts[i + 1] ? X(Math.min(pts[i + 1].t, t1)) : X(t1);
      if (xb < padL || xa > W - padR) return;
      d += `M${r1(xa)} ${r1(Y(p.y))}H${r1(Math.max(xa, xb))}`;
    });
    if (d) svg.append(svgEl('path', { class: 'avgcost', d }));
  }
  // gain/loss against average cost: where the price is above the cost line, the gap and the line are green;
  // below it, red. Built from the same staircase segments as the dashed line.
  let costClip = null;
  if (o.costFill && o.steps?.length && vis[0]) {
    const pts = o.steps.filter(p => p.y !== null), segs = [];
    pts.forEach((p, i) => {
      const xa = Math.max(padL, X(Math.max(p.t, t0))), xb = pts[i + 1] ? X(Math.min(pts[i + 1].t, t1)) : X(t1) + 6;
      if (xb > padL && xa < W) segs.push([r1(xa), r1(Math.max(xa, xb)), r1(Y(p.y))]);
    });
    if (segs.length) {
      const uid = `cf${Math.random().toString(36).slice(2, 8)}`, defs = svgEl('defs');
      const clip = (id, part) => { const c = svgEl('clipPath', { id }); segs.forEach(([a, b, y]) => c.append(svgEl('rect', part === 'up' ? { x: a, y: -50, width: r1(b - a), height: r1(y + 50) } : { x: a, y, width: r1(b - a), height: r1(H - y + 50) }))); defs.append(c); };
      clip(`${uid}u`, 'up'); clip(`${uid}d`, 'down'); svg.append(defs);
      costClip = { up: `url(#${uid}u)`, down: `url(#${uid}d)` };
    }
  }
  // series
  const ends = [];
  vis.forEach((s, si) => {
    const d = s.pts.map((p, k) => `${k ? 'L' : 'M'}${r1(X(p.t))} ${r1(Y(p.y))}`).join('');
    const xA = r1(X(s.pts[0].t)), xZ = r1(X(s.pts.at(-1).t));
    if (costClip && si === 0) {
      svg.append(svgEl('path', { class: 'area s-up gl', d: `${d}L${xZ} ${H - padB}L${xA} ${H - padB}Z`, 'clip-path': costClip.up }));
      svg.append(svgEl('path', { class: 'area s-down gl', d: `${d}L${xZ} ${padT - 60}L${xA} ${padT - 60}Z`, 'clip-path': costClip.down }));
    } else if (s.area) {
      const baseY = o.base !== null && o.base !== undefined ? Y(o.base) : H - padB;
      svg.append(svgEl('path', { class: `area ${s.cls}`, d: `${d}L${xZ} ${r1(baseY)}L${xA} ${r1(baseY)}Z` }));
    }
    const line = svgEl('path', { class: `sline ${s.cls}${s.dash ? ' dash' : ''}`, d, 'stroke-width': s.width || 2 });
    svg.append(line);
    if (costClip && si === 0) for (const k of ['up', 'down']) svg.append(svgEl('path', { class: `sline s-${k}`, d, 'stroke-width': (s.width || 2) + 0.4, 'clip-path': costClip[k] }));
    if (!reduceMotion() && !state.drawn) {
      const len = line.getTotalLength?.() || 0;
      if (len) { line.style.strokeDasharray = s.dash ? '' : `${len}`; if (!s.dash) { line.style.strokeDashoffset = `${len}`; requestAnimationFrame(() => { line.style.transition = 'stroke-dashoffset .7s ease-out'; line.style.strokeDashoffset = '0'; }); } }
    }
    const last = s.pts.at(-1);
    svg.append(svgEl('circle', { class: `enddot ${s.cls}`, cx: r1(X(last.t)), cy: r1(Y(last.y)), r: 4 }));
    ends.push({ s, y: Y(last.y), x: X(last.t), v: last.y });
  });
  state.drawn = true;
  // markers
  const mk = g('markers');
  const markerPos = [];
  for (const m of marks) {
    let y = m.y;
    if (!Number.isFinite(y)) {
      const s = vis.find(v => v.id === m.series) || vis[0];
      y = s ? nearestY(s.pts, m.t) : null;
    }
    if (!Number.isFinite(y)) continue;
    const x = X(m.t), yy = Y(y), zz = narrow ? 7 : 8.5;
    if (m.kind === 'buy' || m.kind === 'sell') mk.append(svgEl('circle', { class: `mkhalo ${m.kind}`, cx: r1(x), cy: r1(yy), r: r1(zz * 1.9) }));
    let node;
    if (m.kind === 'buy') node = svgEl('path', { class: 'mk buy', d: `M${r1(x)} ${r1(yy - zz)}L${r1(x + zz)} ${r1(yy + zz * 0.8)}L${r1(x - zz)} ${r1(yy + zz * 0.8)}Z` });
    else if (m.kind === 'sell') node = svgEl('path', { class: 'mk sell', d: `M${r1(x)} ${r1(yy + zz)}L${r1(x + zz)} ${r1(yy - zz * 0.8)}L${r1(x - zz)} ${r1(yy - zz * 0.8)}Z` });
    else if (m.kind === 'trade') node = svgEl('circle', { class: 'mk trade', cx: r1(x), cy: r1(yy), r: zz * 0.85 });
    else node = svgEl('rect', { class: `mk ${m.kind}`, x: r1(x - zz * 0.7), y: r1(yy - zz * 0.7), width: r1(zz * 1.4), height: r1(zz * 1.4), transform: `rotate(45 ${r1(x)} ${r1(yy)})` });
    mk.append(node);
    markerPos.push({ m, x, y: yy });
  }
  if (o.stepLabel && o.steps?.length) {
    const lastStep = o.steps.filter(p => p.y !== null && p.t <= t1).at(-1);
    if (lastStep) ends.push({ s: { short: 'avg cost', cls: 's-gold', label: o.stepLabel }, y: Y(lastStep.y), x: X(t1) - 4 });
  }
  // end labels, nudged apart
  if (endLabels) {
    ends.sort((a, b) => a.y - b.y);
    let prev = -1e9;
    for (const e of ends) {
      const y = Math.max(e.y, prev + font * 2.4);
      prev = y;
      svg.append(svgEl('text', { class: 'endname', x: r1(e.x + 9), y: r1(y - 2), 'font-size': font - 0.5 }, e.s.short || e.s.name));
      svg.append(svgEl('text', { class: `endval ${e.s.cls}`, x: r1(e.x + 9), y: r1(y + font + 1), 'font-size': font + 2 }, e.s.label ?? (o.endFmt || o.yFmt)(e.v)));
    }
  }
  // interaction layer
  const cross = svgEl('line', { class: 'cross', y1: padT, y2: H - padB, x1: -10, x2: -10, visibility: 'hidden' });
  const dots = vis.map(s => svgEl('circle', { class: `hdot ${s.cls}`, r: 4.5, cx: -10, cy: -10, visibility: 'hidden' }));
  const brush = svgEl('rect', { class: 'brush', y: padT, height: H - padT - padB, x: 0, width: 0 });
  svg.append(cross, ...dots, brush);
  host.prepend(svg);
  const tip = tipFor(host);
  const times = [...new Set(vis.flatMap(s => s.pts.map(p => p.t)))].sort((a, b) => a - b);
  let cur = -1;
  const showAt = (i, px) => {
    if (i < 0 || i >= times.length) return;
    cur = i;
    const t = times[i], x = X(t);
    cross.setAttribute('x1', r1(x)); cross.setAttribute('x2', r1(x)); cross.setAttribute('visibility', 'visible');
    const rows = [];
    vis.forEach((s, k) => {
      const p = s.pts.find(q => q.t === t) || nearestPt(s.pts, t);
      if (!p) { dots[k].setAttribute('visibility', 'hidden'); return; }
      dots[k].setAttribute('cx', r1(X(p.t))); dots[k].setAttribute('cy', r1(Y(p.y))); dots[k].setAttribute('visibility', 'visible');
      rows.push({ key: s.cls, label: s.name, value: (o.tipFmt || o.yFmt)(p.y, s, p), y: p.y });
    });
    rows.sort((a, b) => b.y - a.y);
    const near = markerPos.filter(mp => Math.abs(mp.x - x) < 11);
    const extra = (o.tipExtra ? o.tipExtra(t) : []) || [];
    const note = [o.tipNote ? o.tipNote(t) : null, o.onPick ? 'Click, or tap again, to open this day.' : null].filter(Boolean).join(' ') || null;
    fillTip(tip, (o.tipTitle || fmtTipDate)(t), [...rows, ...extra, ...near.map(mp => ({ key: `mkk ${mp.m.kind}`, label: mp.m.sub || '', value: mp.m.label }))], note);
    placeTip(tip, host, px ?? x, Math.min(...vis.map((s, k) => (dots[k].getAttribute('visibility') === 'visible' ? Number(dots[k].getAttribute('cy')) : H)), H / 2));
  };
  const hide = () => { tip.hidden = true; cross.setAttribute('visibility', 'hidden'); dots.forEach(d => d.setAttribute('visibility', 'hidden')); };
  const idxAt = px => {
    const t = t0 + ((px - padL) / (W - padL - padR)) * (t1 - t0);
    let best = 0, bd = Infinity;
    times.forEach((tt2, i) => { const d = Math.abs(tt2 - t); if (d < bd) { bd = d; best = i; } });
    return best;
  };
  const local = e => { const b = svg.getBoundingClientRect(); return (e.clientX - b.left) * (W / b.width); };
  // lastPointer: the pointer of the latest press. On iOS Safari a tap's click event is a MouseEvent with no
  // pointerType, so the click handler asks the press (pointerdown), not the click, whether it was a touch.
  let drag = null, dragged = false, armed = false, tapped = -1, lastPointer = 'mouse';
  svg.addEventListener('pointerdown', e => {
    dragged = false;
    lastPointer = e.pointerType || 'mouse';
    cancelPick();
    // a tap shows that day's card and keeps it (until a tap elsewhere or Escape); with onPick, a second tap
    // on the same day opens it
    if (!isMouse(e)) { const x = local(e), i = idxAt(x); armed = i === tapped && !tip.hidden; tapped = i; showAt(i, x * (svg.getBoundingClientRect().width / W)); pin(host, hide); }
    if (o.zoom === false || e.button) return;
    drag = { x0: local(e), id: e.pointerId, type: e.pointerType };
  });
  svg.addEventListener('pointermove', e => {
    const x = local(e);
    if (drag && drag.type === 'mouse' && Math.abs(x - drag.x0) > 4) {
      const a = Math.max(padL, Math.min(drag.x0, x)), b = Math.min(W - padR, Math.max(drag.x0, x));
      brush.setAttribute('x', r1(a)); brush.setAttribute('width', r1(b - a));
      dragged = true;   // the brush shows: this press is a drag, never a click on a day
    }
    showAt(idxAt(x), x * (svg.getBoundingClientRect().width / W));
  });
  svg.addEventListener('pointerup', e => {
    if (!drag) return;
    const x = local(e), a = Math.min(drag.x0, x), b = Math.max(drag.x0, x);
    const was = drag; drag = null;
    brush.setAttribute('width', 0);
    if (was.type === 'mouse' && b - a > 12) {
      dragged = true;
      cancelPick();
      const tA = t0 + ((a - padL) / (W - padL - padR)) * (t1 - t0), tB = t0 + ((b - padL) / (W - padL - padR)) * (t1 - t0);
      if (times.filter(t => t >= tA && t <= tB).length >= 2) {
        state.zoom = [tA, tB];
        if (o.onZoom) o.onZoom(state.zoom); else render(host, o, state);
      }
    }
  });
  svg.addEventListener('pointerleave', e => { if (!drag && isMouse(e)) hide(); });
  if (o.onPick) {
    svg.style.cursor = 'pointer';
    svg.addEventListener('click', e => {
      const touch = lastPointer !== 'mouse';
      // a touch: the first tap on a day only pins its card; a second tap on the same day opens it
      if (dragged || (touch && !armed)) return;
      const t = times[idxAt(local(e))];
      cancelPick();
      if (t === undefined) return;
      if (touch) o.onPick(t);
      else if (e.detail < 2) host._pickTimer = setTimeout(() => { host._pickTimer = 0; o.onPick(t); }, 500);   // 500 ms: the Windows default double-click time (council round 2)
    });
  }
  svg.addEventListener('dblclick', () => { cancelPick(); if (state.zoom) { state.zoom = null; o.onZoom ? o.onZoom(null) : render(host, o, state); } });
  svg.addEventListener('keydown', e => {
    if (e.key === 'ArrowRight' || e.key === 'ArrowLeft') { e.preventDefault(); showAt(Math.max(0, Math.min(times.length - 1, (cur < 0 ? times.length - 1 : cur + (e.key === 'ArrowRight' ? 1 : -1))))); }
    else if (e.key === 'Enter' && o.onPick && cur >= 0) { e.preventDefault(); o.onPick(times[cur]); }
    else if (e.key === 'Home') { e.preventDefault(); showAt(0); } else if (e.key === 'End') { e.preventDefault(); showAt(times.length - 1); }
    else if (e.key === 'Escape') { cancelPick(); hide(); if (state.zoom) { state.zoom = null; o.onZoom ? o.onZoom(null) : render(host, o, state); } }
  });
  svg.addEventListener('blur', () => { if (pinned.get(host) !== hide) hide(); });
  if (state.zoom) {
    const btn = h('button', 'zoomreset', 'Reset zoom');
    btn.type = 'button';
    btn.onclick = () => { cancelPick(); state.zoom = null; o.onZoom ? o.onZoom(null) : render(host, o, state); };
    host.append(btn);
  }
}
const fmtTipDate = t => new Intl.DateTimeFormat('en-US', { timeZone: 'America/New_York', weekday: 'short', month: 'short', day: 'numeric', year: 'numeric' }).format(t);
function nearestPt(pts, t) {
  let best = null, bd = Infinity;
  for (const p of pts) { const d = Math.abs(p.t - t); if (d < bd) { bd = d; best = p; } }
  return bd < 4 * 864e5 ? best : null;
}
function nearestY(pts, t) {
  // value at t on a step-wise basis: the last point at or before t (or the first one)
  let y = pts[0]?.y;
  for (const p of pts) { if (p.t <= t) y = p.y; else break; }
  return y;
}

// ---------- horizontal bars (diverging around zero, or plain) ----------
// rows: [{ key, label, sub?, value, cls?, swatch?, href?, tip?: (tip) => void }]
export function hbars(host, rows, { fmt, height = 26, labelW = 120, diverging = true, valueW = 64, axisFmt } = {}) {
  host.classList.add('chost');
  const draw = () => {
    host.querySelectorAll(':scope > svg').forEach(n => n.remove());
    const W = Math.max(280, host.clientWidth || 600), narrow = W < 520;
    const lw = narrow ? Math.min(labelW, 74) : labelW, vw = valueW;
    const H = rows.length * height + 24;
    const vals = rows.map(r => r.value).filter(Number.isFinite);
    let lo = diverging ? Math.min(0, ...vals) : 0, hi = Math.max(0, ...vals);
    if (hi === lo) hi = lo + 1;
    const x0 = lw + 8, x1 = W - vw;
    const X = v => x0 + (v - lo) / (hi - lo) * (x1 - x0);
    const svg = svgEl('svg', { viewBox: `0 0 ${W} ${H}`, width: W, height: H, class: 'ichart bars', role: 'img' });
    const { ticks } = niceTicks(lo, hi, narrow ? 3 : 5);
    for (const v of ticks.filter(v => v >= lo - 1e-12 && v <= hi + 1e-12)) {
      svg.append(svgEl('line', { class: v === 0 ? 'zero' : 'grid', x1: r1(X(v)), x2: r1(X(v)), y1: 0, y2: H - 20 }));
      svg.append(svgEl('text', { class: 'axis', x: r1(X(v)), y: H - 5, 'text-anchor': 'middle', 'font-size': 11 }, (axisFmt || fmt)(v)));
    }
    rows.forEach((r, i) => {
      const y = i * height, cy = y + height / 2;
      const g = svgEl('g', { class: 'barrow' });
      g.append(svgEl('rect', { class: 'hit', x: 0, y, width: W, height }));
      // r.swatch: a class such as 'sec-cyclical' (sector colour, decision D13) drawn as a small square before the label
      if (r.swatch) g.append(svgEl('rect', { class: `bsw ${r.swatch}`, x: 0, y: r1(cy - 4.5), width: 9, height: 9, rx: 2 }));
      g.append(svgEl('text', { class: 'blabel', x: r.swatch ? 14 : 0, y: cy + 4.5 }, r.label));
      if (r.sub && !narrow) g.append(svgEl('text', { class: 'bsub', x: lw, y: cy + 4, 'text-anchor': 'end' }, r.sub));
      if (Number.isFinite(r.value)) {
        const a = X(Math.min(0, r.value)), b = X(Math.max(0, r.value));
        const bh = Math.min(16, height - 8);
        g.append(svgEl('rect', { class: `bar ${r.cls || (r.value >= 0 ? 'pos' : 'neg')}`, x: r1(a), y: r1(cy - bh / 2), width: r1(Math.max(1.5, b - a)), height: bh, rx: 3 }));
        g.append(svgEl('text', { class: 'bval', x: W, y: cy + 4.5, 'text-anchor': 'end' }, fmt(r.value)));
      } else g.append(svgEl('text', { class: 'bval muted', x: W, y: cy + 4.5, 'text-anchor': 'end' }, '—'));
      if (r.href) markLink(g, r.href, r.label);
      svg.append(g);
      if (r.tip) markTip(host, g, r.tip);
    });
    host.prepend(svg);
  };
  draw(); watchWidth(host, draw);
}

// ---------- vertical columns (income by month, monthly returns) ----------
// cols: [{ label, value, cls?, tip?: (tip) => void }]
export function columns(host, cols, { fmt, height = 200, axisFmt } = {}) {
  host.classList.add('chost');
  const draw = () => {
    host.querySelectorAll(':scope > svg').forEach(n => n.remove());
    const W = Math.max(260, host.clientWidth || 500), H = height, padB = 24, padT = 18;
    const vals = cols.map(c => c.value);
    let lo = Math.min(0, ...vals), hi = Math.max(0, ...vals);
    if (hi === lo) hi = lo + 1;
    const { ticks } = niceTicks(lo, hi, 3);
    lo = Math.min(lo, ticks[0]); hi = Math.max(hi, ticks.at(-1));
    const Y = v => padT + (1 - (v - lo) / (hi - lo)) * (H - padT - padB);
    const svg = svgEl('svg', { viewBox: `0 0 ${W} ${H}`, width: W, height: H, class: 'ichart cols', role: 'img' });
    for (const v of ticks) {
      svg.append(svgEl('line', { class: v === 0 ? 'zero' : 'grid', x1: 0, x2: W, y1: r1(Y(v)), y2: r1(Y(v)) }));
      svg.append(svgEl('text', { class: 'axis', x: 0, y: r1(Y(v) - 4), 'font-size': 11 }, (axisFmt || fmt)(v)));
    }
    const left = 48, slot = (W - left) / Math.max(1, cols.length), bw = Math.min(56, slot * 0.62);
    cols.forEach((c, i) => {
      const cx = left + slot * (i + 0.5);
      const g = svgEl('g', { class: 'colg' });
      g.append(svgEl('rect', { class: 'hit', x: r1(cx - slot / 2), y: 0, width: r1(slot), height: H }));
      const a = Y(Math.max(0, c.value)), b = Y(Math.min(0, c.value));
      g.append(svgEl('rect', { class: `bar ${c.cls || (c.value >= 0 ? 'pos' : 'neg')}`, x: r1(cx - bw / 2), y: r1(a), width: r1(bw), height: r1(Math.max(1.5, b - a)), rx: 3 }));
      g.append(svgEl('text', { class: 'axis', x: r1(cx), y: H - 6, 'text-anchor': 'middle', 'font-size': 11 }, c.label));
      if (c.showValue !== false && Number.isFinite(c.value)) g.append(svgEl('text', { class: 'cval', x: r1(cx), y: r1((c.value >= 0 ? a : b + 14) - 5), 'text-anchor': 'middle', 'font-size': 11.5 }, fmt(c.value)));
      svg.append(g);
      if (c.tip) markTip(host, g, c.tip);
    });
    host.prepend(svg);
  };
  draw(); watchWidth(host, draw);
}

// ---------- heatmap (correlation) ----------
// labels: [string], M: matrix, colorOf(v) -> css colour, fmt(v)
export function heatmap(host, labels, M, { colorOf, fmt, tip, cell = null } = {}) {
  host.classList.add('chost');
  const draw = () => {
    host.querySelectorAll(':scope > svg').forEach(n => n.remove());
    const W = Math.max(280, host.clientWidth || 600), n = labels.length;
    const lab = W < 520 ? 40 : 56;
    const c = cell || Math.max(14, Math.min(44, (W - lab) / n));
    const H = lab + n * c, Wd = lab + n * c;
    const svg = svgEl('svg', { viewBox: `0 0 ${Wd} ${H}`, width: Wd, height: H, class: 'ichart heat', role: 'img' });
    labels.forEach((l, i) => {
      svg.append(svgEl('text', { class: 'hlabel', x: lab - 6, y: r1(lab + i * c + c / 2 + 4), 'text-anchor': 'end', 'font-size': c < 22 ? 9.5 : 11 }, l));
      svg.append(svgEl('text', { class: 'hlabel', x: 0, y: 0, 'text-anchor': 'start', 'font-size': c < 22 ? 9.5 : 11, transform: `translate(${r1(lab + i * c + c / 2 + 4)} ${lab - 6}) rotate(-90)` }, l));
    });
    M.forEach((row, i) => row.forEach((v, j) => {
      // the diagonal (a holding against itself, always 1) is drawn as a quiet empty cell so it does not
      // shout louder than the real pairs
      const diag = i === j && labels.length === row.length;
      const r = svgEl('rect', { class: `hcell${diag ? ' diag' : ''}`, x: r1(lab + j * c + 1), y: r1(lab + i * c + 1), width: r1(c - 2), height: r1(c - 2), rx: 2, fill: diag ? 'var(--surface)' : Number.isFinite(v) ? colorOf(v) : 'var(--surface2)' });
      svg.append(r);
      if (c >= 30 && Number.isFinite(v) && i !== j) svg.append(svgEl('text', { class: `hval ${Math.abs(v) > 0.55 ? 'inv' : ''}`, x: r1(lab + j * c + c / 2), y: r1(lab + i * c + c / 2 + 4), 'text-anchor': 'middle', 'font-size': 10.5 }, fmt(v)));
      if (tip && !diag) markTip(host, r, t => tip(t, i, j, v));
    }));
    host.prepend(svg);
  };
  draw(); watchWidth(host, draw);
}

// Diverging colour for a value in [-max, max]: down colour through the neutral surface to the up colour,
// mixed in CSS so it follows the theme.
export function divColor(v, max, { pos = 'var(--up)', neg = 'var(--down)', mid = 'var(--surface2)' } = {}) {
  const t = Math.max(-1, Math.min(1, v / max));
  const pct = Math.round(Math.pow(Math.abs(t), 0.8) * 100);
  return `color-mix(in oklab, ${t >= 0 ? pos : neg} ${pct}%, ${mid})`;
}
export function seqColor(v, max, hue = 'var(--spy)', mid = 'var(--surface2)') {
  const t = Math.max(0, Math.min(1, v / max));
  return `color-mix(in oklab, ${hue} ${Math.round(12 + t * 80)}%, ${mid})`;
}

// ---------- scatter with a reference line (beta against return) ----------
// pts: [{ x, y, r?: weight 0-1, label, cls?, href?, tip: (tip) => void }]; line: { slope, intercept, label }
export function scatter(host, pts, { xFmt, yFmt, xLabel = '', yLabel = '', line = null, height } = {}) {
  host.classList.add('chost');
  const draw = () => {
    host.querySelectorAll(':scope > svg').forEach(n => n.remove());
    const W = Math.max(280, host.clientWidth || 600), narrow = W < 560;
    const H = height || (narrow ? 300 : 380), padL = 46, padR = 16, padT = 16, padB = 40;
    const xs = pts.map(p => p.x).concat(0), ys = pts.map(p => p.y).concat(0);
    if (line) ys.push(line.intercept + line.slope * Math.min(...xs), line.intercept + line.slope * Math.max(...xs));
    let x0 = Math.min(...xs), x1 = Math.max(...xs), y0 = Math.min(...ys), y1 = Math.max(...ys);
    const px = (x1 - x0) * 0.08 || 0.1, py = (y1 - y0) * 0.1 || 0.01;
    x0 -= px; x1 += px; y0 -= py; y1 += py;
    const tx = niceTicks(x0, x1, narrow ? 4 : 6), ty = niceTicks(y0, y1, narrow ? 4 : 5);
    x0 = Math.min(x0, tx.ticks[0]); x1 = Math.max(x1, tx.ticks.at(-1)); y0 = Math.min(y0, ty.ticks[0]); y1 = Math.max(y1, ty.ticks.at(-1));
    const X = v => padL + (v - x0) / (x1 - x0) * (W - padL - padR), Y = v => padT + (1 - (v - y0) / (y1 - y0)) * (H - padT - padB);
    const svg = svgEl('svg', { viewBox: `0 0 ${W} ${H}`, width: W, height: H, class: 'ichart scat', role: 'img' });
    for (const v of tx.ticks) { svg.append(svgEl('line', { class: v === 0 ? 'zero' : 'grid', x1: r1(X(v)), x2: r1(X(v)), y1: padT, y2: H - padB })); svg.append(svgEl('text', { class: 'axis', x: r1(X(v)), y: H - padB + 16, 'text-anchor': 'middle', 'font-size': 11 }, xFmt(v))); }
    for (const v of ty.ticks) { svg.append(svgEl('line', { class: v === 0 ? 'zero' : 'grid', x1: padL, x2: W - padR, y1: r1(Y(v)), y2: r1(Y(v)) })); svg.append(svgEl('text', { class: 'axis', x: padL - 6, y: r1(Y(v) + 4), 'text-anchor': 'end', 'font-size': 11 }, yFmt(v))); }
    svg.append(svgEl('text', { class: 'axis', x: W - padR, y: H - 6, 'text-anchor': 'end', 'font-size': 11.5 }, xLabel));
    svg.append(svgEl('text', { class: 'axis', x: padL, y: padT - 4, 'font-size': 11.5 }, yLabel));
    if (line) {
      const a = x0, b = x1;
      svg.append(svgEl('line', { class: 'refline', x1: r1(X(a)), y1: r1(Y(line.intercept + line.slope * a)), x2: r1(X(b)), y2: r1(Y(line.intercept + line.slope * b)) }));
      const lx = narrow ? x1 - (x1 - x0) * 0.02 : x1 - (x1 - x0) * 0.02;
      svg.append(svgEl('text', { class: 'reflabel', x: r1(X(lx)), y: r1(Y(line.intercept + line.slope * lx) + (line.slope < 0 ? -8 : 16)), 'text-anchor': 'end', 'font-size': 11.5 }, line.label));
    }
    // dots, biggest first so small ones stay on top; labels nudged away from each other
    const placed = [];
    [...pts].sort((a, b) => (b.r || 0) - (a.r || 0)).forEach(p => {
      const cx = X(p.x), cy = Y(p.y), rr = 4 + Math.sqrt(p.r || 0) * (narrow ? 22 : 30);
      const g = svgEl('g', { class: `sdot ${p.cls || ''}` });
      g.append(svgEl('circle', { class: 'hit', cx: r1(cx), cy: r1(cy), r: Math.max(12, rr + 4) }));
      g.append(svgEl('circle', { class: 'dot', cx: r1(cx), cy: r1(cy), r: r1(rr) }));
      let ly = cy - rr - 4;
      for (const q of placed) if (Math.abs(q.x - cx) < 34 && Math.abs(q.y - ly) < 12) ly = q.y - 12;
      placed.push({ x: cx, y: ly });
      g.append(svgEl('text', { class: 'slabel', x: r1(cx), y: r1(ly), 'text-anchor': 'middle', 'font-size': narrow ? 10.5 : 11.5 }, p.label));
      if (p.href) markLink(g, p.href, p.label);
      svg.append(g);
      if (p.tip) markTip(host, g, p.tip);
    });
    host.prepend(svg);
  };
  draw(); watchWidth(host, draw);
}

// ---------- split bars: two parts per row (market part, own part) and a tick for the total ----------
// rows: [{ label, a, b, total, tip }] a = first part (e.g. market), b = second part (own)
export function splitBars(host, rows, { fmt, labelW = 64, height = 30, aCls = 'spy', bCls = 'club', axisFmt } = {}) {
  host.classList.add('chost');
  const draw = () => {
    host.querySelectorAll(':scope > svg').forEach(n => n.remove());
    const W = Math.max(280, host.clientWidth || 600), vw = 62, H = rows.length * height + 24;
    const vals = rows.flatMap(r => [r.a, r.b, r.total, 0]);
    let lo = Math.min(...vals), hi = Math.max(...vals);
    const { ticks } = niceTicks(lo, hi, W < 520 ? 3 : 5);
    lo = Math.min(lo, ticks[0]); hi = Math.max(hi, ticks.at(-1));
    const x0 = labelW + 6, x1 = W - vw, X = v => x0 + (v - lo) / (hi - lo) * (x1 - x0);
    const svg = svgEl('svg', { viewBox: `0 0 ${W} ${H}`, width: W, height: H, class: 'ichart bars', role: 'img' });
    for (const v of ticks) { svg.append(svgEl('line', { class: v === 0 ? 'zero' : 'grid', x1: r1(X(v)), x2: r1(X(v)), y1: 0, y2: H - 20 })); svg.append(svgEl('text', { class: 'axis', x: r1(X(v)), y: H - 5, 'text-anchor': 'middle', 'font-size': 11 }, (axisFmt || fmt)(v))); }
    rows.forEach((r, i) => {
      const y = i * height, g = svgEl('g', { class: 'barrow' }), bh = Math.min(9, (height - 10) / 2);
      g.append(svgEl('rect', { class: 'hit', x: 0, y, width: W, height }));
      g.append(svgEl('text', { class: 'blabel', x: 0, y: y + height / 2 + 4.5 }, r.label));
      const bar = (v, yy, cls) => { const a = X(Math.min(0, v)), b = X(Math.max(0, v)); g.append(svgEl('rect', { class: `bar ${cls}`, x: r1(a), y: r1(yy), width: r1(Math.max(1.5, b - a)), height: bh, rx: 2 })); };
      bar(r.a, y + height / 2 - bh - 1, aCls);
      bar(r.b, y + height / 2 + 1, bCls);
      g.append(svgEl('line', { class: 'tot', x1: r1(X(r.total)), x2: r1(X(r.total)), y1: r1(y + 3), y2: r1(y + height - 3) }));
      g.append(svgEl('text', { class: 'bval', x: W, y: y + height / 2 + 4.5, 'text-anchor': 'end' }, fmt(r.total)));
      svg.append(g);
      if (r.tip) markTip(host, g, r.tip);
    });
    host.prepend(svg);
  };
  draw(); watchWidth(host, draw);
}
