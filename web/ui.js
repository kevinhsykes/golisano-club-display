// Drawing helpers shared by the TV and the web pages. Everything returns SVG markup strings sized by a
// viewBox, so one function serves a 1920x1080 slide and a 390-wide phone. No dependencies.
import { fmtShortDate, ratingsCount } from './core.js';

export const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const r1 = x => Math.round(x * 10) / 10;

// ---------- sparkline ----------
export function sparkline(values, { w = 240, h = 56, stroke = 3, base = null, cls = '' } = {}) {
  // base is a price (average cost, buy or sale price): one that is missing (NaN from Number(undefined))
  // or 0 (Number(null)) is left out, instead of blanking the line (NaN range) or squashing it (0 to price).
  if (!(Number.isFinite(base) && base > 0)) base = null;
  const ys = values.filter(Number.isFinite);
  if (ys.length < 2) return `<svg viewBox="0 0 ${w} ${h}" class="spark ${cls}"></svg>`;
  let lo = Math.min(...ys), hi = Math.max(...ys);
  if (base !== null) { lo = Math.min(lo, base); hi = Math.max(hi, base); }
  const pad = stroke * 1.5, span = hi - lo || 1;
  const x = i => pad + (i / (ys.length - 1)) * (w - pad * 2), y = v => pad + (1 - (v - lo) / span) * (h - pad * 2);
  const d = ys.map((v, i) => `${i ? 'L' : 'M'}${r1(x(i))} ${r1(y(v))}`).join('');
  const dirc = ys.at(-1) > ys[0] ? 'up' : ys.at(-1) < ys[0] ? 'down' : 'flat';
  const area = `${d}L${r1(x(ys.length - 1))} ${h}L${r1(x(0))} ${h}Z`;
  return `<svg viewBox="0 0 ${w} ${h}" class="spark ${dirc} ${cls}" preserveAspectRatio="none" aria-hidden="true">`
    + `<path class="spark-area" d="${area}"/>`
    + (base !== null ? `<line class="spark-base" x1="0" x2="${w}" y1="${r1(y(base))}" y2="${r1(y(base))}"/>` : '')
    + `<path class="spark-line" d="${d}" stroke-width="${stroke}" vector-effect="non-scaling-stroke"/>`
    + `<circle class="spark-dot" cx="${r1(x(ys.length - 1))}" cy="${r1(y(ys.at(-1)))}" r="${stroke * 1.4}"/></svg>`;
}

// ---------- time-series chart: one or more lines, gridlines, date ticks, end labels ----------
// series: [{ name, cls, points: [{t, y}], label? }]. fmt: y value -> axis text.
export function timeChart(series, { w, h, fmt, padL = 0, padR = 220, padT = 24, padB = 48, font = 22, base = null, area = true,
  markers = [], steps = [], endLabels = true, yTicks = 4, dateFmt = fmtShortDate } = {}) {
  const all = series.flatMap(s => s.points).concat(steps.filter(s => s.y !== null), markers);
  if (!all.length) return `<svg viewBox="0 0 ${w} ${h}"></svg>`;
  const t0 = Math.min(...all.map(p => p.t)), t1 = Math.max(...series.flatMap(s => s.points).map(p => p.t), ...markers.map(p => p.t));
  let lo = Math.min(...all.map(p => p.y)), hi = Math.max(...all.map(p => p.y));
  if (base !== null) { lo = Math.min(lo, base); hi = Math.max(hi, base); }
  const span = hi - lo || Math.abs(hi) * 0.02 || 1;
  lo -= span * 0.12; hi += span * 0.12;
  const X = t => padL + ((t - t0) / (t1 - t0 || 1)) * (w - padL - padR);
  const Y = v => padT + (1 - (v - lo) / (hi - lo)) * (h - padT - padB);
  let s = `<svg viewBox="0 0 ${w} ${h}" class="tchart" role="img">`;
  s += '<defs>' + series.map((se, i) => `<linearGradient id="g-${se.cls}-${i}" x1="0" x2="0" y1="0" y2="1"><stop offset="0" class="stop-a ${se.cls}"/><stop offset="1" class="stop-b ${se.cls}"/></linearGradient>`).join('') + '</defs>';
  // gridlines with labels on the left edge, above the line
  const raw = (hi - lo) / yTicks, mag = Math.pow(10, Math.floor(Math.log10(raw))), step = [1, 2, 2.5, 5, 10].map(k => k * mag).find(k => k >= raw);
  for (let v = Math.ceil(lo / step) * step; v <= hi; v += step) {
    s += `<line class="grid" x1="${padL}" x2="${w - padR + 12}" y1="${r1(Y(v))}" y2="${r1(Y(v))}"/>`;
    s += `<text class="axis" x="${padL}" y="${r1(Y(v) - 8)}" font-size="${font}">${esc(fmt(v))}</text>`;
  }
  if (base !== null) s += `<line class="baseline" x1="${padL}" x2="${w - padR + 12}" y1="${r1(Y(base))}" y2="${r1(Y(base))}"/>`;
  // date ticks: first, last and month starts that do not collide
  const ts = series[0].points.map(p => p.t);
  const months = [];
  const d0 = new Date(t0); d0.setUTCDate(1); d0.setUTCHours(12);
  for (let d = new Date(d0); d.getTime() <= t1; d.setUTCMonth(d.getUTCMonth() + 1)) if (d.getTime() > t0) months.push(d.getTime());
  const ticks = [t0, ...months, t1];
  let lastX = -1e9;
  ticks.forEach((t, i) => {
    const x = X(t), anchor = i === 0 ? 'start' : i === ticks.length - 1 ? 'end' : 'middle';
    const wTxt = font * 3.4;
    if (i !== ticks.length - 1 && x - lastX < wTxt * 1.6) return;
    if (i > 0 && i < ticks.length - 1 && X(t1) - x < wTxt * 1.4) return;
    lastX = x;
    s += `<text class="axis" x="${r1(x)}" y="${h - 10}" text-anchor="${anchor}" font-size="${font}">${esc(dateFmt(t))}</text>`;
  });
  void ts;
  // steps (average cost) under the lines
  if (steps.length) {
    // A staircase: each level runs until the next trade, then moves to the new average.
    // The last level runs a little past the newest price so a same-day change is still visible.
    const pts = steps.filter(p => p.y !== null);
    const endX = X(t1) + Math.min(padR * 0.25, 40);
    let d = '';
    pts.forEach((p, i) => {
      const x0 = Math.max(padL, X(p.t)), x1 = pts[i + 1] ? X(pts[i + 1].t) : endX;
      d += `${i ? 'L' : 'M'}${r1(x0)} ${r1(Y(p.y))}H${r1(x1)}`;
    });
    s += `<path class="avgcost" d="${d}"/>`;
    if (pts.length && steps.at(-1).y !== null) s += `<text class="avgcost-label" x="${r1(endX + 6)}" y="${r1(Y(pts.at(-1).y) + font * 0.35)}" font-size="${font}">Avg ${esc(fmt(pts.at(-1).y))}</text>`;
  }
  // lines + areas
  const ends = [];
  series.forEach((se, i) => {
    const pts = se.points.filter(p => Number.isFinite(p.y));
    if (pts.length < 2) return;
    const d = pts.map((p, k) => `${k ? 'L' : 'M'}${r1(X(p.t))} ${r1(Y(p.y))}`).join('');
    if (area && i === 0) s += `<path class="area ${se.cls}" fill="url(#g-${se.cls}-${i})" d="${d}L${r1(X(pts.at(-1).t))} ${h - padB}L${r1(X(pts[0].t))} ${h - padB}Z"/>`;
    s += `<path class="line ${se.cls}" d="${d}"/>`;
    const last = pts.at(-1);
    s += `<circle class="end ${se.cls}" cx="${r1(X(last.t))}" cy="${r1(Y(last.y))}" r="${font * 0.36}"/>`;
    ends.push({ se, y: Y(last.y), x: X(last.t), v: last.y });
  });
  // trade markers
  markers.forEach(m => {
    const x = X(m.t), y = Y(m.y), z = font * 0.55;
    s += m.type === 'buy'
      ? `<path class="mk buy" d="M${r1(x)} ${r1(y - z)}L${r1(x + z)} ${r1(y + z * 0.8)}L${r1(x - z)} ${r1(y + z * 0.8)}Z"/>`
      : `<path class="mk sell" d="M${r1(x)} ${r1(y + z)}L${r1(x + z)} ${r1(y - z * 0.8)}L${r1(x - z)} ${r1(y - z * 0.8)}Z"/>`;
  });
  if (endLabels) {
    // Each label (name over value) needs font * 2.3 of height. Push overlapping labels down, then, if the
    // lowest would pass the plot's foot, push the stack back up; never above the plot's top (issue #88).
    ends.sort((a, b) => a.y - b.y);
    const gap = font * 2.3, top = padT + font * 0.75, foot = h - padB - font * 1.05;
    const ys = [];
    ends.forEach((e, i) => ys.push(Math.max(e.y, i ? ys[i - 1] + gap : -1e9)));
    for (let i = ys.length - 1; i >= 0; i--) ys[i] = Math.max(top, Math.min(ys[i], i === ys.length - 1 ? foot : ys[i + 1] - gap));
    for (const [i, e] of ends.entries()) {
      const y = ys[i];
      s += `<text class="endlabel ${e.se.cls}" x="${r1(e.x + font * 0.9)}" y="${r1(y - font * 0.15)}" font-size="${font * 0.9}">${esc(e.se.name)}</text>`;
      s += `<text class="endvalue ${e.se.cls}" x="${r1(e.x + font * 0.9)}" y="${r1(y + font * 1.05)}" font-size="${font * 1.35}">${esc(e.se.label ?? fmt(e.v))}</text>`;
    }
  }
  return s + '</svg>';
}

// ---------- money flow: sources -> one pool -> uses ----------
// Money is fungible, so the honest picture is every source pouring into one pool and the pool
// paying for every use (no claim about which sale paid for which buy).
// sources/uses: [{ value, cls }]. Slots: the vertical centre of each card (0-1), set by the caller.
export function flowSvg(sources, uses, { w, h, bar = 18, pool = 26, gap = 10, leftSlots, rightSlots, poolLabel = '' }) {
  const total = Math.max(sources.reduce((a, s) => a + s.value, 0), uses.reduce((a, s) => a + s.value, 0));
  const poolH = h * 0.62;
  const k = poolH / total;
  const px = w / 2 - pool / 2, py = (h - poolH) / 2;
  let s = `<svg viewBox="0 0 ${w} ${h}" class="flow" aria-hidden="true">`;
  const ribbon = (x0, y0a, y0b, x1, y1a, y1b, cls) => {
    const mx = (x0 + x1) / 2;
    return `<path class="rib ${cls}" d="M${r1(x0)} ${r1(y0a)}C${r1(mx)} ${r1(y0a)} ${r1(mx)} ${r1(y1a)} ${r1(x1)} ${r1(y1a)}L${r1(x1)} ${r1(y1b)}C${r1(mx)} ${r1(y1b)} ${r1(mx)} ${r1(y0b)} ${r1(x0)} ${r1(y0b)}Z"/>`;
  };
  let acc = py;
  sources.forEach((src, i) => {
    const hh = src.value * k, cy = leftSlots[i] * h, y0 = cy - hh / 2;
    s += ribbon(bar, y0, y0 + hh, px, acc, acc + hh, src.cls);
    s += `<rect class="node ${src.cls}" x="0" y="${r1(y0)}" width="${bar}" height="${r1(Math.max(hh, 3))}" rx="3"/>`;
    acc += hh;
  });
  acc = py;
  uses.forEach((u, i) => {
    const hh = u.value * k, cy = rightSlots[i] * h, y0 = cy - hh / 2;
    s += ribbon(px + pool, acc, acc + hh, w - bar, y0, y0 + hh, u.cls);
    s += `<rect class="node ${u.cls}" x="${w - bar}" y="${r1(y0)}" width="${bar}" height="${r1(Math.max(hh, 3))}" rx="3"/>`;
    acc += hh;
  });
  s += `<rect class="pool" x="${r1(px)}" y="${r1(py)}" width="${pool}" height="${r1(poolH)}" rx="4"/>`;
  if (poolLabel) {
    const pw = poolLabel.length * 13 + 32;
    s += `<rect class="pool-pill" x="${r1(w / 2 - pw / 2)}" y="${r1(py - 62)}" width="${pw}" height="42" rx="21"/><text class="pool-label" x="${w / 2}" y="${r1(py - 33)}" text-anchor="middle">${esc(poolLabel)}</text>`;
  }
  void gap;
  return s + '</svg>';
}

// ---------- squarified treemap ----------
// items: [{ value, ... }] -> same items with x, y, w, h inside the rect.
export function treemap(items, x, y, w, h) {
  const total = items.reduce((a, i) => a + i.value, 0);
  const scale = (w * h) / total;
  const rest = items.map(i => ({ ...i, area: i.value * scale })).sort((a, b) => b.area - a.area);
  const out = [];
  let rx = x, ry = y, rw = w, rh = h;
  const worst = (row, side) => {
    const s = row.reduce((a, r) => a + r.area, 0);
    return Math.max(...row.map(r => Math.max((side * side * r.area) / (s * s), (s * s) / (side * side * r.area))));
  };
  let row = [];
  const layoutRow = () => {
    const s = row.reduce((a, r) => a + r.area, 0);
    if (rw >= rh) {
      const cw = s / rh; let cy = ry;
      row.forEach(r => { const ch = r.area / cw; out.push({ ...r, x: rx, y: cy, w: cw, h: ch }); cy += ch; });
      rx += cw; rw -= cw;
    } else {
      const ch = s / rw; let cx = rx;
      row.forEach(r => { const cw = r.area / ch; out.push({ ...r, x: cx, y: ry, w: cw, h: ch }); cx += cw; });
      ry += ch; rh -= ch;
    }
    row = [];
  };
  while (rest.length) {
    const side = Math.min(rw, rh), next = rest[0];
    if (!row.length || worst([...row, next], side) <= worst(row, side)) { row.push(rest.shift()); }
    else layoutRow();
  }
  if (row.length) layoutRow();
  return out;
}

// Diverging colour for a day move: -3% .. +3% from red through slate to green.
export function moveColor(x, { max = 0.03 } = {}) {
  if (!Number.isFinite(x)) return 'rgb(38,48,64)';   // no move on record: the neutral middle, never rgb(NaN,...)
  const t = Math.max(-1, Math.min(1, x / max));
  const mix = (a, b, k) => a.map((v, i) => Math.round(v + (b[i] - v) * k));
  const mid = [38, 48, 64], up = [22, 150, 98], down = [196, 52, 64];
  const c = t >= 0 ? mix(mid, up, Math.pow(t, 0.8)) : mix(mid, down, Math.pow(-t, 0.8));
  return `rgb(${c.join(',')})`;
}

// ---------- outlook dot plot (web): analyst mean, low-high range, CAPM, per holding ----------
// rows from core.projectionStatus().rows. Drawn at the container's real width so text stays its CSS size.
export function outlookSvg(rows, { w, rowH = 28, labelW = 120, lo = -0.3, hi = 1.2 }) {
  const sorted = [...rows].sort((a, b) => (b.implied ?? b.capm ?? -9) - (a.implied ?? a.capm ?? -9));
  const top = 26, H = top + sorted.length * rowH + 4, x0 = labelW, x1 = w - 14;
  const X = v => x0 + (Math.max(lo, Math.min(hi, v)) - lo) / (hi - lo) * (x1 - x0);
  const step = w < 500 ? 0.4 : 0.2;
  let s = `<svg viewBox="0 0 ${w} ${H}" width="${w}" height="${H}" role="img" aria-label="Analyst target and CAPM expected return by holding">`;
  for (let v = Math.ceil(lo / step) * step; v <= hi + 1e-9; v += step) {
    s += `<line class="${Math.abs(v) < 1e-9 ? 'zero' : 'gl'}" x1="${r1(X(v))}" x2="${r1(X(v))}" y1="${top - 6}" y2="${H}"/><text class="ax" x="${r1(X(v))}" y="${top - 12}" text-anchor="middle">${v > 0 ? '+' : ''}${Math.round(v * 100)}%</text>`;
  }
  sorted.forEach((r, i) => {
    const y = top + i * rowH + rowH / 2;
    // one group per holding, with a full-width hit strip: the web page hangs a hover and tap card on it
    // (charts.markTip), so the numbers show on a phone too, where an SVG <title> never does (issue #100)
    const n = r.target ? ratingsCount(r.target) : null;
    const say = r.implied != null && Number.isFinite(r.implied) ? `${r.symbol}: analysts ${(r.implied * 100).toFixed(1)}%${n === null ? '' : ` (${n} ratings)`}` : r.symbol;
    s += `<g class="orow" data-sym="${esc(r.symbol)}" aria-label="${esc(say)}"><rect class="hit" x="0" y="${r1(y - rowH / 2)}" width="${w}" height="${rowH}"/>`;
    s += `<text class="lbl" x="0" y="${r1(y + 4.5)}">${esc(r.symbol.replace('/', '.'))}</text>`;
    // beta, capm and implied are null or a number (core.projectionStatus); != null also covers a caller
    // that leaves one out.
    if (r.beta != null && Number.isFinite(r.beta) && labelW > 90) s += `<text class="lbl2" x="${x0 - 12}" y="${r1(y + 4)}" text-anchor="end">β ${r.beta.toFixed(2)}</text>`;
    if (r.target) {
      const l = Number(r.target.low) / Number(r.price) - 1, h = Number(r.target.high) / Number(r.price) - 1;
      if (Number.isFinite(l) && Number.isFinite(h)) s += `<line class="rng" x1="${r1(X(l))}" x2="${r1(X(h))}" y1="${r1(y)}" y2="${r1(y)}"/>`;
      if (h > hi) s += `<text class="clip" x="${r1(x1 + 3)}" y="${r1(y + 4.5)}">›</text>`;
      if (r.implied != null && Number.isFinite(r.implied)) s += `<circle class="an" cx="${r1(X(r.implied))}" cy="${r1(y)}" r="${rowH * 0.24}"/>`;
    } else s += `<text class="lbl2" x="${r1(x1)}" y="${r1(y + 4)}" text-anchor="end">${r.symbol === 'SPY' ? 'fund: no target' : 'no target listed'}</text>`;
    if (r.capm != null && Number.isFinite(r.capm)) { const c = X(r.capm), z = rowH * 0.17; s += `<rect class="cp" x="${r1(c - z)}" y="${r1(y - z)}" width="${r1(2 * z)}" height="${r1(2 * z)}" transform="rotate(45 ${r1(c)} ${r1(y)})"/>`; }
    s += '</g>';
  });
  return s + '</svg>';
}
