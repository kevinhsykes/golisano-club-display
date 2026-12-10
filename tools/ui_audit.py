#!/usr/bin/env python3
"""Hover (or tap) every tooltip target on every page and report broken tooltips.

    python3 tools/ui_audit.py                                  # every page, serves web/ itself
    python3 tools/ui_audit.py --base http://127.0.0.1:8123/    # a site you already serve
    python3 tools/ui_audit.py --page allocation --size 1440    # one page, one size

What it does, for every web page in docs/addresses.md at 1440x900 (mouse) and 390x844 (touch:
phones do not hover, so it taps), and for tv.html (one run per panel) and board.html at 1920x1080:
1. Finds every hover target: elements with title, data-tip, aria-describedby, role=button or
   tabindex, SVG shapes with an SVG <title>, and SVG shapes or other elements with pointer or mouse
   handlers. Across every chart and treemap it also hovers a grid of points (5x5, --grid).
2. Hovers or taps each one, waits for the tooltip and records: the target's selector, box and the
   label text near it; the tooltip's text, box, smallest font size and lowest text contrast; whether
   the tooltip is inside the screen, clipped by an overflow container, covering its target or the
   cursor; whether it stays after the pointer leaves; console errors raised meanwhile; and a cropped
   picture of target plus tooltip.
3. Flags problems (FLAG_RULES below) and writes report.json (one record per hover) and report.md
   (flags by page and kind, with counts and picture paths).

Output goes to $HOME/snapshots/golisano-ui-audit/ (--out): <page>-<width>/<n>.png, report.json,
report.md. Snap Chromium cannot write to /tmp, so keep --out under your home directory.

Native `title` tooltips are drawn by the operating system, not the page, so for them only the text
is checked (no box, font or contrast). On the phone sizes, taps cannot follow links or press
buttons: the tool blocks every click, so a tooltip that opens only on click is not seen there.

Exit code: 0 no flags, 1 flags found, 2 the audit could not run. Not part of the checks job: it is a
triage tool (README, "Checks"). Standard library only; the browser code is tools/screens.py.
"""
from __future__ import annotations

import argparse
import base64
import json
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.request
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import screens  # noqa: E402  (the CDP client, browser start, local server, console-error reader)

ROOT = screens.ROOT
WEB = screens.WEB
ADDRESSES = ROOT / "docs" / "addresses.md"
DEFAULT_OUT = Path.home() / "snapshots" / "golisano-ui-audit"

WEB_SIZES = screens.WEB_SIZES        # (1440, 900) mouse, (390, 844) touch
TV_SIZE = screens.TV_SIZE
TV_PAGES = screens.TV_PAGES
TOUCH_MAX_WIDTH = 600

MIN_FONT_PX = 11.0
MIN_CONTRAST = 4.5
HIDE_TARGET_SHARE = 0.5              # tooltip covers half of a target ...
HIDE_TARGET_MAX_AREA = 200 * 200     # ... that is small enough for that to matter
LABEL_MAX_CHARS = 120
LABEL_MAX_NUMBERS = 4

# kind: (severity, what it means). Severity orders the report: high first.
FLAG_RULES = {
    "bad-text":        ("high", "tooltip text has NaN, undefined, null, Infinity, [object, $-, -- or a dangling % or $"),
    "label-mismatch":  ("high", "a number in the label next to the target is not in the tooltip"),
    "offscreen":       ("high", "tooltip is partly or fully outside the screen"),
    "clipped":         ("high", "tooltip is cut by a container with overflow hidden, auto or scroll"),
    "text-overlap":    ("high", "two pieces of tooltip text are drawn on top of each other"),
    "empty":           ("high", "tooltip shows with no text"),
    "console-error":   ("high", "the page logged a console error during the hover"),
    "no-tap-tooltip":  ("high", "phone: a tap shows no tooltip where the mouse shows one on desktop"),
    "stale":           ("medium", "the same tooltip text shows for different targets"),
    "sticky":          ("medium", "tooltip stays after the pointer leaves"),
    "low-contrast":    ("medium", f"tooltip text contrast under {MIN_CONTRAST}:1"),
    "small-font":      ("medium", f"tooltip text under {MIN_FONT_PX:g}px"),
    "covers-cursor":   ("low", "tooltip sits under the pointer"),
    "hides-target":    ("low", "tooltip covers most of a small target"),
    "phone-title-only": ("low", "phone: the information is only in a title attribute, which phones never show"),
    "unreachable":     ("low", "another element covers the whole target, so it cannot be hovered"),
}
SEVERITY_RANK = {"high": 0, "medium": 1, "low": 2}
KIND_RANK = {k: i for i, k in enumerate(FLAG_RULES)}


# ---------------------------------------------------------------------------------------------
# Which pages (pure; test/test_ui_audit.py covers these without a browser)

ADDRESS_ROW = re.compile(r"^\|\s*`SITE/([a-z0-9_-]+\.html)(\?[^`]*)?`", re.I | re.M)


def pages_from_addresses(md: str) -> list[tuple[str, str]]:
    """(file, query template) for each .html row of the "Web pages" table, in order."""
    section = md.split("## Web pages", 1)[-1].split("\n## ", 1)[0]
    out: list[tuple[str, str]] = []
    for name, query in ADDRESS_ROW.findall(section):
        if (name, query) not in out:
            out.append((name, query or ""))
    return out


def fill_query(query: str, symbol: str) -> str:
    """Real values for the placeholders in an address: ?s=SYMBOL gets a holding; ?d= and ?m= are
    dropped (the page then shows the latest day or month)."""
    if not query:
        return ""
    parts = []
    for part in query.lstrip("?").split("&"):
        key, _, value = part.partition("=")
        if value == "SYMBOL":
            if symbol:
                parts.append(f"{key}={symbol}")
        elif re.fullmatch(r"Y{4}(-MM(-DD)?)?", value):
            continue
        else:
            parts.append(part)
    return "?" + "&".join(parts) if parts else ""


# ---------------------------------------------------------------------------------------------
# Flag rules (pure)

def text_problems(text: str) -> list[str]:
    """The suspicious tokens in tooltip text, as short descriptions ([] when clean)."""
    found = []
    for name, pattern in (("NaN", r"\bNaN\b"), ("undefined", r"\bundefined\b"), ("null", r"\bnull\b"),
                          ("Infinity", r"\bInfinity\b|∞"), ("[object", r"\[object"),
                          ("$-", r"\$\s*[-−]"), ("--", r"[-−]{2}")):
        if re.search(pattern, text):
            found.append(name)
    for m in re.finditer(r"%", text):
        before = text[:m.start()].rstrip()
        if not before or not before[-1].isdigit():
            found.append("dangling %")
            break
    for m in re.finditer(r"\$", text):
        after = text[m.end():].lstrip()
        if not after or not (after[0].isdigit() or after[0] in "-−"):
            found.append("dangling $")
            break
    return found


_COLOR = re.compile(r"rgba?\(\s*([\d.]+)[,\s]+([\d.]+)[,\s]+([\d.]+)(?:\s*[,/]\s*([\d.]+%?))?\s*\)")
_COLOR_SRGB = re.compile(r"color\(srgb\s+([\d.e-]+)\s+([\d.e-]+)\s+([\d.e-]+)(?:\s*/\s*([\d.]+%?))?\s*\)")


def parse_color(s: str) -> tuple[float, float, float, float] | None:
    """(r, g, b, alpha) with r, g, b in 0..255 from a computed CSS colour, or None if unknown."""
    s = (s or "").strip().lower()
    if s == "transparent":
        return (0.0, 0.0, 0.0, 0.0)

    def alpha(a: str | None) -> float:
        if a is None:
            return 1.0
        return float(a[:-1]) / 100 if a.endswith("%") else float(a)

    m = _COLOR.fullmatch(s)
    if m:
        return (float(m.group(1)), float(m.group(2)), float(m.group(3)), alpha(m.group(4)))
    m = _COLOR_SRGB.fullmatch(s)
    if m:
        return tuple(min(255.0, max(0.0, float(m.group(i)) * 255)) for i in (1, 2, 3)) + (alpha(m.group(4)),)
    return None


def _over(top: tuple, bottom: tuple) -> tuple[float, float, float]:
    a = top[3]
    return tuple(top[i] * a + bottom[i] * (1 - a) for i in range(3))


def _luminance(rgb) -> float:
    def ch(c: float) -> float:
        c = c / 255
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = (ch(c) for c in rgb[:3])
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(fg: str, backgrounds: list[str]) -> float | None:
    """WCAG contrast of text colour fg over the stack of background colours, innermost first (the
    element's own background, then its parent's, ...). The stack sits on white. None if a colour
    cannot be read."""
    base = (255.0, 255.0, 255.0)
    layers = []
    for b in backgrounds:
        c = parse_color(b)
        if c is None:
            return None
        layers.append(c)
        if c[3] >= 1:
            break
    for c in reversed(layers):
        base = _over(c, base)
    f = parse_color(fg)
    if f is None:
        return None
    text = _over(f, base)
    hi, lo = sorted((_luminance(text), _luminance(base)), reverse=True)
    return round((hi + 0.05) / (lo + 0.05), 2)


def inside(inner: dict, outer: dict, slack: float = 1.0) -> bool:
    return (inner["x"] >= outer["x"] - slack and inner["y"] >= outer["y"] - slack
            and inner["x"] + inner["w"] <= outer["x"] + outer["w"] + slack
            and inner["y"] + inner["h"] <= outer["y"] + outer["h"] + slack)


def overlap_area(a: dict, b: dict) -> float:
    w = min(a["x"] + a["w"], b["x"] + b["w"]) - max(a["x"], b["x"])
    h = min(a["y"] + a["h"], b["y"] + b["h"]) - max(a["y"], b["y"])
    return max(0.0, w) * max(0.0, h)


def contains_point(r: dict, x: float, y: float) -> bool:
    return r["x"] <= x <= r["x"] + r["w"] and r["y"] <= y <= r["y"] + r["h"]


_NUM = re.compile(r"(?P<sign>[-−+])?\s?(?P<cur>\$)?\s?(?P<int>\d{1,3}(?:,\d{3})+|\d+)(?P<dec>\.\d+)?"
                  r"(?:\s?(?P<unit>%|pts?\b|[kmb]\b))?", re.I)


def numbers(text: str) -> list[tuple[str, float, int]]:
    """(kind, absolute value, decimals) for each percent, points or dollar figure in text. Bare
    numbers (dates, counts) are left out."""
    out = []
    for m in _NUM.finditer(text or ""):
        unit = (m.group("unit") or "").lower()
        kind = "$" if m.group("cur") else "%" if unit == "%" else "pts" if unit.startswith("pt") else ""
        if not kind:
            continue
        value = float(m.group("int").replace(",", "") + (m.group("dec") or ""))
        if kind == "$" and unit in ("k", "m", "b"):
            value *= {"k": 1e3, "m": 1e6, "b": 1e9}[unit]
        out.append((kind, value, len(m.group("dec") or "") - (1 if m.group("dec") else 0)))
    return out


def label_mismatches(label: str, tip: str) -> list[str]:
    """Numbers in the visible label that the tooltip contradicts: the tooltip has figures of the
    same kind (%, pts, $) but none equal to the label's figure after rounding."""
    if not label or not tip or len(label) > LABEL_MAX_CHARS:
        return []
    shown = numbers(label)
    if not shown or len(shown) > LABEL_MAX_NUMBERS:
        return []
    said = numbers(tip)
    out = []
    for kind, value, dec in shown:
        same = [(v, d) for k, v, d in said if k == kind]
        if not same:
            continue
        if not any(abs(value - v) <= 0.5 * 10 ** -min(dec, d) + 1e-9 for v, d in same):
            out.append(f"label {value:.{dec}f}{kind} not in tooltip ({', '.join(f'{v:.{d}f}{kind}' for v, d in same)})")
    return out


def text_overlaps(pieces: list[dict], share: float = 0.2) -> list[str]:
    """Pairs of tooltip text pieces whose drawn text boxes overlap by more than `share` of the
    smaller box. pieces: [{text, boxes: [{x, y, w, h}]}]."""
    out = []
    for i, a in enumerate(pieces):
        for b in pieces[i + 1:]:
            for ra in a.get("boxes") or []:
                hit = next((rb for rb in b.get("boxes") or []
                            if overlap_area(ra, rb) > share * min(ra["w"] * ra["h"], rb["w"] * rb["h"])), None)
                if hit:
                    out.append(f"{a['text'][:30]!r} over {b['text'][:30]!r}")
                    break
    return out


def flag(kind: str, detail: str) -> dict:
    return {"kind": kind, "severity": FLAG_RULES[kind][0], "detail": detail}


def record_flags(rec: dict) -> list[dict]:
    """Flags that one hover record raises on its own (stale and phone checks need several records:
    cross_flags)."""
    out = []
    tip = rec.get("tooltip")
    vw, vh = rec["width"], rec["height"]
    if rec.get("unreachable"):
        out.append(flag("unreachable", "no point of the target reaches it; covered by " + (rec.get("hit") or "?")))
    for e in rec.get("console_errors") or []:
        out.append(flag("console-error", e[:200]))
    if not tip:
        return out
    text = (tip.get("text") or "").strip()
    if not text:
        out.append(flag("empty", "the tooltip is shown with no text"))
    else:
        bad = text_problems(text)
        if bad:
            out.append(flag("bad-text", f"{', '.join(bad)} in: {text[:160]}"))
        bad_mm = label_mismatches(rec.get("label") or "", text)
        if bad_mm:
            out.append(flag("label-mismatch", "; ".join(bad_mm) + f" (label: {rec['label'][:80]})"))
    if tip.get("kind") != "dom":
        return out
    r = tip.get("rect")
    if r:
        screen = {"x": 0, "y": 0, "w": vw, "h": vh}
        if not inside(r, screen):
            gone = overlap_area(r, screen) == 0
            out.append(flag("offscreen", ("fully off the screen" if gone else "partly off the screen")
                            + f": box x={r['x']:.0f} y={r['y']:.0f} w={r['w']:.0f} h={r['h']:.0f}, screen {vw}x{vh}"))
        for c in tip.get("clippers") or []:
            if not inside(r, c["rect"]):
                out.append(flag("clipped", f"cut by {c['selector']} (overflow {c.get('overflow', '?')})"))
                break
        pt = rec.get("point")
        if pt and rec.get("input") == "mouse" and contains_point(r, pt["x"], pt["y"]):
            out.append(flag("covers-cursor", f"pointer at {pt['x']:.0f},{pt['y']:.0f} is under the tooltip"))
        t = rec.get("target_rect")
        if t and 0 < t["w"] * t["h"] <= HIDE_TARGET_MAX_AREA and overlap_area(r, t) >= HIDE_TARGET_SHARE * t["w"] * t["h"]:
            out.append(flag("hides-target", f"covers {overlap_area(r, t) / (t['w'] * t['h']):.0%} of the target"))
    if tip.get("overlaps"):
        out.append(flag("text-overlap", "; ".join(tip["overlaps"][:4]) + (f" and {len(tip['overlaps']) - 4} more" if len(tip["overlaps"]) > 4 else "")))
    fs = tip.get("font_px")
    if fs is not None and fs < MIN_FONT_PX:
        out.append(flag("small-font", f"{fs:g}px text"))
    cr = tip.get("contrast")
    if cr is not None and cr < MIN_CONTRAST:
        out.append(flag("low-contrast", f"{cr:.2f}:1 ({tip.get('contrast_text', '')[:60]})"))
    if rec.get("sticky"):
        out.append(flag("sticky", "still shown after the pointer left"))
    return out


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


def same_term(a: dict, b: dict) -> bool:
    """Both targets are links to the same glossary term (data-learn) on one page. Each link shows that
    term's one card, so the same text is expected, not a stale card (issue #100)."""
    return bool(a.get("term")) and a.get("term") == b.get("term") and a.get("page_label") == b.get("page_label")


def same_thing(a: dict, b: dict) -> bool:
    """The two records point at the same thing (the target-like element under the point, which ua.prep
    resolves a grid point to). A grid cell lands on different things at different sizes (the chart at
    1440, the legend under the shorter chart at 390; a dot at 1440, blank plot at 390), so its desktop
    tooltip says nothing about what a tap on that cell should show."""
    return (a.get("thing") or a.get("selector", "")) == (b.get("thing") or b.get("selector", ""))


def cross_flags(records: list[dict]) -> None:
    """Add stale, no-tap-tooltip and phone-title-only flags. records: every hover of one page (all
    sizes). Changes the records in place. A record's "thing" is the element hovered (for a grid
    point, the target-like element under it), so a grid point over a target is not a different
    target. Stale needs two different labels: a blank spot of a chart has none to compare. Two links to
    the same glossary term on one page share that term's card by design, so they are not stale."""
    by_size: dict[str, list[dict]] = defaultdict(list)
    for r in records:
        by_size[r["size"]].append(r)
    for recs in by_size.values():
        first: dict[str, dict] = {}
        for r in recs:
            tip = r.get("tooltip")
            if not tip or tip.get("kind") != "dom" or not _norm(tip.get("text")):
                continue
            text = _norm(tip["text"])
            seen = first.get(text)
            if seen is None:
                first[text] = r
            elif same_term(seen, r):
                continue
            elif (seen["key"] != r["key"] and seen.get("thing", seen["key"]) != r.get("thing", r["key"])
                  and _norm(seen.get("label")) and _norm(r.get("label"))
                  and _norm(seen.get("label")) != _norm(r.get("label"))):
                r["flags"].append(flag("stale", f"same text as #{seen['n']} ({seen['selector']}, label "
                                                f"{_norm(seen.get('label'))[:40]!r}): {text[:80]}"))
    mouse = {r["key"]: r for r in records if r["input"] == "mouse" and r["width"] != TV_SIZE[0]}
    for r in records:
        if r["input"] != "touch":
            continue
        d = mouse.get(r["key"])
        if not d or not d.get("tooltip") or (r.get("source") == "grid" and not same_thing(d, r)):
            continue
        kind = d["tooltip"].get("kind")
        has = r.get("tooltip") and r["tooltip"].get("kind") == "dom"
        if kind == "dom" and not has:
            r["flags"].append(flag("no-tap-tooltip", f"desktop #{d['n']} shows: {_norm(d['tooltip']['text'])[:80]}"))
        elif kind == "aria" and (r.get("tooltip") or {}).get("on_page"):
            continue  # aria-describedby names text already shown on the page (the what-if slider's result)
        elif kind in ("title", "aria") and not has:
            r["flags"].append(flag("phone-title-only", f"title text: {_norm(d['tooltip']['text'])[:80]}"))


def flag_rank(f: dict) -> tuple[int, int]:
    return (SEVERITY_RANK[f["severity"]], KIND_RANK[f["kind"]])


# ---------------------------------------------------------------------------------------------
# Reports (pure)

def summarize(records: list[dict]) -> dict:
    out: dict[str, dict] = {}
    for r in records:
        s = out.setdefault(f"{r['page_label']} @ {r['size']}", {"hovers": 0, "tooltips": 0, "flags": 0, "by_kind": Counter()})
        s["hovers"] += 1
        s["tooltips"] += 1 if r.get("tooltip") else 0
        s["flags"] += len(r["flags"])
        for f in r["flags"]:
            s["by_kind"][f["kind"]] += 1
    for s in out.values():
        s["by_kind"] = dict(s["by_kind"].most_common())
    return out


def worst(records: list[dict], n: int = 10) -> list[tuple[dict, dict]]:
    """The n worst (record, flag) pairs, one per page and kind (report.md lists every one)."""
    pairs = sorted(((f, r) for r in records for f in r["flags"]), key=lambda p: (flag_rank(p[0]), p[1]["n"]))
    out, seen = [], set()
    for f, r in pairs:
        key = (r["page_label"], f["kind"])
        if key in seen:
            continue
        seen.add(key)
        out.append((r, f))
        if len(out) == n:
            break
    return out


def markdown(records: list[dict], meta: dict, examples: int = 12) -> str:
    def cell(s: str) -> str:
        return str(s).replace("|", "\\|").replace("\n", " ")

    total_flags = sum(len(r["flags"]) for r in records)
    lines = ["# UI audit: tooltips and hover targets", "",
             f"Site: `{meta['base']}` · run {meta['started']} · {len(records)} hovers · {total_flags} flags", "",
             "Flag kinds: " + "; ".join(f"**{k}** ({v[0]}): {v[1]}" for k, v in FLAG_RULES.items()), "",
             "## Per page", "", "| Page | Size | Hovers | Tooltips seen | Flags | Kinds |", "|---|---|---:|---:|---:|---|"]
    for key, s in summarize(records).items():
        page, size = key.split(" @ ")
        kinds = ", ".join(f"{k} {v}" for k, v in s["by_kind"].items()) or "-"
        lines.append(f"| `{cell(page)}` | {size} | {s['hovers']} | {s['tooltips']} | {s['flags']} | {cell(kinds)} |")
    lines += ["", "## Worst 10", ""]
    for i, (r, f) in enumerate(worst(records), 1):
        lines.append(f"{i}. **{f['kind']}** ({f['severity']}) `{r['page_label']}` {r['size']} #{r['n']} "
                     f"`{cell(r['selector'])}`: {cell(f['detail'])}  \n   picture: `{r.get('screenshot') or '-'}`")
    lines += ["", "## Flags by page and kind", ""]
    by_page: dict[str, list[dict]] = defaultdict(list)
    for r in records:
        if r["flags"]:
            by_page[r["page_label"]].append(r)
    for page, recs in by_page.items():
        lines += [f"### {page}", ""]
        kinds: dict[str, list[tuple[dict, dict]]] = defaultdict(list)
        for r in recs:
            for f in r["flags"]:
                kinds[f["kind"]].append((r, f))
        for kind in sorted(kinds, key=lambda k: KIND_RANK[k]):
            items = kinds[kind]
            lines += [f"**{kind}** ({FLAG_RULES[kind][0]}): {len(items)}", "",
                      "| # | Size | Target | Detail | Picture |", "|---:|---|---|---|---|"]
            for r, f in items[:examples]:
                lines.append(f"| {r['n']} | {r['size']} | `{cell(r['selector'][:70])}` | {cell(f['detail'][:180])} | "
                             f"`{cell(r.get('screenshot') or '-')}` |")
            if len(items) > examples:
                lines.append(f"| | | | and {len(items) - examples} more (report.json) | |")
            lines.append("")
    if meta.get("problems"):
        lines += ["## Pages that could not be audited", ""] + [f"- {p}" for p in meta["problems"]] + [""]
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------------------------------------
# The in-page side: finds targets and tooltips, measures them. Installed once per page load.

AGENT_JS = r"""
(() => {
  if (window.__ua) return 'again';
  const TIPCLASS = /(^|[\s_-])(c?tip|tooltip|tt|popover|hovercard)([\s_-]|$)/i;
  const HOVER_EVENTS = ['pointerenter', 'pointerover', 'pointermove', 'mouseenter', 'mouseover', 'mousemove', 'touchstart', 'focus', 'focusin'];
  const muts = new Set();
  const cls = n => (n && n.getAttribute && n.getAttribute('class')) || '';
  const isTipLike = n => n.nodeType === 1 && (n.getAttribute('role') === 'tooltip' || TIPCLASS.test(cls(n)) || n.hasAttribute('data-tooltip'));
  const visible = n => {
    if (!n || !n.isConnected || !n.getClientRects().length) return false;
    const r = n.getBoundingClientRect();
    if (r.width < 1 || r.height < 1) return false;
    const cs = getComputedStyle(n);
    if (cs.visibility === 'hidden' || cs.display === 'none') return false;
    for (let p = n; p && p.nodeType === 1; p = p.parentElement) if (+getComputedStyle(p).opacity < 0.05) return false;
    return true;
  };
  const rectOf = n => { const r = n.getBoundingClientRect(); return { x: r.left, y: r.top, w: r.width, h: r.height }; };
  const esc = s => (window.CSS && CSS.escape) ? CSS.escape(s) : s;
  const cssPath = n => {
    const parts = [];
    for (let e = n; e && e.nodeType === 1 && e !== document.body && parts.length < 6; e = e.parentElement) {
      if (e.id && !/^ua-/.test(e.id)) { parts.unshift('#' + esc(e.id)); break; }
      let p = e.tagName.toLowerCase();
      const c = cls(e).split(/\s+/).filter(x => x && !/^(hot|on|active|ua-)/.test(x))[0];
      if (c) p += '.' + esc(c);
      const sib = e.parentElement ? [...e.parentElement.children].filter(s => s.tagName === e.tagName) : [];
      if (sib.length > 1) p += `:nth-of-type(${sib.indexOf(e) + 1})`;
      parts.unshift(p);
    }
    return parts.join(' > ');
  };
  const textOf = n => ((n.innerText !== undefined ? n.innerText : n.textContent) || '').replace(/\s+/g, ' ').trim();
  const labelFor = n => {
    if (!n || n === document.body || n === document.documentElement || n instanceof SVGSVGElement) return '';
    const own = textOf(n);
    if (own && own.length <= 160) return own;
    if (n instanceof SVGElement) {
      const g = n.closest('g');
      if (g && !g.matches('svg > g:only-child')) {
        const t = [...g.querySelectorAll('text')].map(x => x.textContent.trim()).filter(Boolean).join(' ');
        if (t && t.length <= 160) return t;
      }
    }
    const row = n.closest('tr, li');
    if (row) { const t = textOf(row); if (t && t.length <= 160) return t; }
    return '';
  };
  // the glossary term a target links to (<span data-learn="beta">), '' for anything else
  const termOf = n => { const e = n && n.closest && n.closest('[data-learn]'); return e ? e.getAttribute('data-learn') : ''; };
  const titleFor = n => {
    for (let e = n, i = 0; e && e.nodeType === 1 && i < 4; e = e.parentElement, i++) {
      if (e.hasAttribute('title') && e.getAttribute('title').trim()) return { kind: 'title', text: e.getAttribute('title') };
      const t = e instanceof SVGElement && [...e.children].find(c => c.tagName.toLowerCase() === 'title');
      if (t && t.textContent.trim()) return { kind: 'title', text: t.textContent };
    }
    return null;
  };
  const listeners = n => {
    try { const L = window.__ua_gel ? window.__ua_gel(n) : {}; return HOVER_EVENTS.filter(e => L[e] && L[e].length); } catch (e) { return []; }
  };

  const ua = window.__ua = { list: [], base: new Map(), href: location.href };
  ua.find = (maxTargets, grid) => {
    const seen = new Set(), targets = [];
    const add = (n, why) => {
      if (seen.has(n) || n === document.body || n === document.documentElement || isTipLike(n) || n.closest('[role=tooltip]')) return;
      if (!visible(n)) return;
      seen.add(n); targets.push({ n, why });
    };
    const all = [...document.querySelectorAll('body *')];
    for (const n of all) {
      const why = [];
      if (n.hasAttribute('title') && n.getAttribute('title').trim() && n.tagName.toLowerCase() !== 'iframe') why.push('title');
      if (n.hasAttribute('data-tip') || n.hasAttribute('data-tooltip')) why.push('data-tip');
      if (n.hasAttribute('aria-describedby')) why.push('aria-describedby');
      if (n.getAttribute('role') === 'button') why.push('role=button');
      if (n.hasAttribute('tabindex') && n.getAttribute('tabindex') !== '-1') why.push('tabindex');
      if (n instanceof SVGGraphicsElement && !(n instanceof SVGSVGElement)) {
        if ([...n.children].some(c => c.tagName.toLowerCase() === 'title')) why.push('svg-title');
        const L = listeners(n); if (L.length) why.push('svg-handler:' + L.join('/'));
      } else if (!why.length && !(n instanceof SVGElement) && n.tagName !== 'IFRAME') {
        const L = listeners(n).filter(e => e !== 'focus' && e !== 'focusin');
        if (L.length) why.push('handler:' + L.join('/'));
      }
      if (why.length) add(n, why.join(' '));
    }
    const list = targets.slice(0, maxTargets).map(t => ({ el: t.n, src: 'target', why: t.why }));
    // charts and treemaps: a grid of points over each, outermost container only
    const charts = [];
    for (const n of document.querySelectorAll('.chost, .tmap, [class*="treemap"], [class*="chart"], svg, canvas')) {
      if (!visible(n) || charts.some(c => c.contains(n))) continue;
      const r = n.getBoundingClientRect();
      if (r.width < 120 || r.height < 60 || n.closest('a, button') || n.tagName === 'svg' && n.closest('.ibtn, .qr, .qr-mini')) continue;
      if (n.tagName.toLowerCase() === 'svg' && !n.querySelector('rect, path, circle, line, polyline, polygon')) continue;
      for (let i = charts.length - 1; i >= 0; i--) if (n.contains(charts[i])) charts.splice(i, 1);
      charts.push(n);
    }
    for (const c of charts) for (let j = 0; j < grid; j++) for (let i = 0; i < grid; i++)
      list.push({ el: c, src: 'grid', why: `grid ${i + 1},${j + 1} of ${grid}x${grid}`, fx: (i + 0.5) / grid, fy: (j + 0.5) / grid, cell: `${i},${j}` });
    ua.list = list;
    return { total: targets.length, kept: Math.min(targets.length, maxTargets), charts: charts.length, items: list.length };
  };
  ua.neutral = () => {
    const W = innerWidth, H = innerHeight;
    const spots = [[W - 3, H - 3], [3, H - 3], [W / 2, H - 3], [W - 3, H / 2], [3, H / 2], [W - 3, 3], [3, 3], [W / 2, 3]];
    for (const [x, y] of spots) {
      const e = document.elementFromPoint(x, y);
      if (!e || e === document.documentElement || e === document.body) return { x, y };
      if (e.closest('a, button, [title], [tabindex], [role=button], svg, canvas, input, select, label, summary, .chost, .tmap, iframe')) continue;
      if (listeners(e).length) continue;
      return { x, y };
    }
    return { x: W - 3, y: H - 3 };
  };
  ua.prep = i => {
    const t = ua.list[i];
    if (!t || !t.el.isConnected || !visible(t.el)) return { ok: false, why: 'gone or hidden' };
    t.el.scrollIntoView({ block: 'center', inline: 'center', behavior: 'instant' });
    const r = rectOf(t.el);
    let pts;
    if (t.src === 'grid') pts = [[r.x + r.w * t.fx, r.y + r.h * t.fy]];
    else {
      pts = [[r.x + r.w / 2, r.y + r.h / 2]];
      for (const fy of [0.3, 0.5, 0.7]) for (const fx of [0.25, 0.5, 0.75]) pts.push([r.x + r.w * fx, r.y + r.h * fy]);
      // a term that wraps onto two lines has a wide box mostly over other text: try each line's middle too
      const lines = [...t.el.getClientRects()];
      if (lines.length > 1) for (const b of lines) if (b.width > 0 && b.height > 0) pts.push([b.left + b.width / 2, b.top + b.height / 2]);
    }
    let hit = null, onScreen = false;
    for (const [x, y] of pts) {
      if (x < 0 || y < 0 || x >= innerWidth || y >= innerHeight) continue;
      onScreen = true;
      const e = document.elementFromPoint(x, y);
      if (!hit) hit = e;
      if (t.src === 'grid' || (e && (e === t.el || t.el.contains(e)))) {
        // on a grid point, the thing hovered is the nearest target-like element under the point
        let o = e;
        if (t.src === 'grid' && e) {
          const c = e.closest('a, button, [tabindex]:not([tabindex="-1"]), [role=button], [title], [data-tip]');
          if (c && t.el.contains(c) && c !== t.el) o = c;
        }
        return { ok: true, x, y, rect: t.src === 'grid' && o ? rectOf(o) : r, selector: cssPath(t.el),
                 hit: o ? cssPath(o) : '', thing: t.src === 'grid' ? (o ? cssPath(o) : '') : cssPath(t.el), label: t.src === 'grid' ? (o && o !== t.el && !(o instanceof SVGSVGElement) ? labelFor(o) : '') : labelFor(t.el),
                 why: t.why, src: t.src, cell: t.cell || '', iframe: !!(e && e.tagName === 'IFRAME'), term: termOf(t.src === 'grid' ? o : t.el) };
      }
    }
    if (!onScreen) return { ok: false, why: 'off screen even after scrolling (inside a clipped or scrolled box)' };
    return { ok: true, unreachable: true, x: r.x + r.w / 2, y: r.y + r.h / 2, rect: r, selector: cssPath(t.el), hit: hit ? cssPath(hit) : '', thing: cssPath(t.el),
             label: labelFor(t.el), why: t.why, src: t.src, cell: '', term: termOf(t.el) };
  };
  const tipCandidates = () => {
    const c = new Set([...document.querySelectorAll('[role=tooltip], [data-tooltip], [class*="tip"], [class*="popover"]')].filter(isTipLike));
    for (const m of muts) {
      for (let e = m, i = 0; e && e.nodeType === 1 && e !== document.body && i < 8; e = e.parentElement, i++) {
        if (isTipLike(e)) { c.add(e); break; }
        const cs = getComputedStyle(e);
        if ((cs.position === 'absolute' || cs.position === 'fixed') && cs.pointerEvents === 'none' && textOf(e)) { c.add(e); break; }
      }
    }
    return [...c].filter(visible);
  };
  ua.arm = () => {
    muts.clear();
    ua.base = new Map(tipCandidates().map(n => [n, textOf(n) + '|' + JSON.stringify(rectOf(n))]));
    return ua.base.size;
  };
  const textStyles = tip => {
    const out = [];
    const walker = document.createTreeWalker(tip, NodeFilter.SHOW_TEXT);
    const els = new Set();
    for (let t = walker.nextNode(); t; t = walker.nextNode()) if (t.textContent.trim() && t.parentElement) els.add(t.parentElement);
    for (const e of els) {
      if (!visible(e)) continue;
      const cs = getComputedStyle(e);
      const bgs = [];
      for (let p = e; p && p.nodeType === 1; p = p.parentElement) {
        const b = getComputedStyle(p).backgroundColor;
        bgs.push(b);
        if (/^rgb\(/.test(b) || /^color\(srgb [^/]*\)$/.test(b)) break;
      }
      const boxes = [];
      for (const c of e.childNodes) {
        if (c.nodeType !== 3 || !c.textContent.trim()) continue;
        const rg = document.createRange(); rg.selectNodeContents(c);
        for (const r of rg.getClientRects()) if (r.width > 0 && r.height > 0) boxes.push({ x: r.left, y: r.top, w: r.width, h: r.height });
      }
      out.push({ text: textOf(e).slice(0, 60), color: cs.color, bgs, font_px: parseFloat(cs.fontSize), boxes });
    }
    return out;
  };
  const clippers = el => {
    const out = [];
    let pos = getComputedStyle(el).position;
    for (let p = el.parentElement; p && p !== document.body && p !== document.documentElement; p = p.parentElement) {
      const cs = getComputedStyle(p);
      const fx = cs.transform !== 'none' || cs.filter !== 'none' || cs.perspective !== 'none' || /paint|strict|content/.test(cs.contain);
      const isCB = pos === 'fixed' ? fx : pos === 'absolute' ? (cs.position !== 'static' || fx) : true;
      if (!isCB) continue;
      if (cs.overflowX !== 'visible' || cs.overflowY !== 'visible') out.push({ selector: cssPath(p), rect: rectOf(p), overflow: `${cs.overflowX} ${cs.overflowY}` });
      pos = cs.position;
    }
    return out;
  };
  ua.measure = (i, x, y) => {
    const t = ua.list[i];
    const cands = tipCandidates().filter(n => {
      if (t && (n === t.el || n.contains(t.el))) return false;
      const was = ua.base.get(n);
      return was === undefined || was !== textOf(n) + '|' + JSON.stringify(rectOf(n));
    });
    const desc = t && t.el.getAttribute && t.el.getAttribute('aria-describedby');
    let tip = null;
    if (desc) { const d = document.getElementById(desc.split(/\s+/)[0]); if (d && visible(d) && cands.includes(d)) tip = d; }
    if (!tip && cands.length) {
      const dist = n => { const r = n.getBoundingClientRect(); const dx = Math.max(r.left - x, 0, x - r.right), dy = Math.max(r.top - y, 0, y - r.bottom); return dx * dx + dy * dy; };
      tip = cands.sort((a, b) => dist(a) - dist(b))[0];
    }
    const hitEl = t && (t.src === 'grid' ? document.elementFromPoint(x, y) : t.el);
    const res = { href: location.href, viewport: { w: innerWidth, h: innerHeight }, scroll: { x: visualViewport ? visualViewport.pageLeft : scrollX, y: visualViewport ? visualViewport.pageTop : scrollY } };
    if (tip) {
      ua.tip = tip;
      res.tooltip = { kind: 'dom', selector: cssPath(tip), text: (tip.innerText || tip.textContent || '').trim(), rect: rectOf(tip), styles: textStyles(tip), clippers: clippers(tip) };
      // a glossary card (web/cards.js) marks the term it belongs to; a tap may snap to a term next to the point
      if (tip.id) { const a = document.querySelector(`[aria-describedby~="${esc(tip.id)}"]`); if (a) res.tooltip.term = termOf(a); }
    } else {
      ua.tip = null;
      const nat = hitEl && titleFor(hitEl);
      if (nat) res.tooltip = { kind: 'title', text: nat.text.trim(), rect: null };
      else if (desc) { const d = document.getElementById(desc.split(/\s+/)[0]); if (d) res.tooltip = { kind: 'aria', text: textOf(d), rect: null, on_page: visible(d) }; }
    }
    return res;
  };
  ua.still = () => !!(ua.tip && visible(ua.tip));
  new MutationObserver(ms => { for (const m of ms) muts.add(m.target.nodeType === 1 ? m.target : m.target.parentElement); })
    .observe(document.body, { subtree: true, childList: true, attributes: true, characterData: true });
  return 'ok';
})()
"""

BLOCK_CLICKS_JS = r"""
(() => { if (window.__ua_noclick) return; window.__ua_noclick = true;
  for (const t of ['click', 'submit', 'auxclick', 'dblclick'])
    addEventListener(t, e => { e.preventDefault(); e.stopImmediatePropagation(); }, true); })()
"""


# ---------------------------------------------------------------------------------------------
# Browser side

class Page:
    """One page open in its own browser context, at one size, with the agent installed."""

    def __init__(self, cdp: screens.CDP, url: str, width: int, height: int, theme: str, wait: float):
        self.cdp, self.url, self.width, self.height, self.wait = cdp, url, width, height, wait
        self.touch = width < TOUCH_MAX_WIDTH
        self.ctx = cdp.send("Target.createBrowserContext")["browserContextId"]
        target = cdp.send("Target.createTarget", {"url": "about:blank", "browserContextId": self.ctx})["targetId"]
        self.session = cdp.send("Target.attachToTarget", {"targetId": target, "flatten": True})["sessionId"]
        for domain in ("Page", "Runtime", "Log"):
            cdp.send(f"{domain}.enable", session=self.session)
        cdp.send("Page.setLifecycleEventsEnabled", {"enabled": True}, self.session)
        cdp.send("Emulation.setDeviceMetricsOverride", {"width": width, "height": height, "deviceScaleFactor": 1,
                                                         "mobile": self.touch}, self.session)
        if self.touch:
            cdp.send("Emulation.setTouchEmulationEnabled", {"enabled": True, "maxTouchPoints": 5}, self.session)
        cdp.send("Emulation.setEmulatedMedia", {"features": [{"name": "prefers-color-scheme", "value": theme}]}, self.session)
        self.load()

    def load(self) -> None:
        frame = self.cdp.send("Page.navigate", {"url": self.url}, self.session)["frameId"]
        screens._settle(self.cdp, self.session, frame, self.wait)
        self.eval("window.__ua_gel = (typeof getEventListeners === 'function') ? getEventListeners : null", api=True)
        if self.touch:
            self.eval(BLOCK_CLICKS_JS)
        self.eval(AGENT_JS)

    def eval(self, expr: str, api: bool = False):
        r = self.cdp.send("Runtime.evaluate", {"expression": expr, "returnByValue": True, "includeCommandLineAPI": api,
                                               "awaitPromise": False}, self.session)
        if "exceptionDetails" in r:
            raise RuntimeError("page script failed: " + json.dumps(r["exceptionDetails"])[:300])
        return r.get("result", {}).get("value")

    def point(self, x: float, y: float) -> None:
        if self.touch:
            pts = [{"x": x, "y": y, "radiusX": 2, "radiusY": 2, "force": 1, "id": 1}]
            self.cdp.send("Input.dispatchTouchEvent", {"type": "touchStart", "touchPoints": pts}, self.session)
            self.cdp.send("Input.dispatchTouchEvent", {"type": "touchEnd", "touchPoints": []}, self.session)
        else:
            self.cdp.send("Input.dispatchMouseEvent", {"type": "mouseMoved", "x": x, "y": y, "button": "none"}, self.session)

    def shot(self, clip: dict, path: Path) -> None:
        data = base64.b64decode(self.cdp.send("Page.captureScreenshot", {"format": "png", "clip": clip}, self.session,
                                              timeout=30)["data"])
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)

    def console_errors(self, base: str) -> list[str]:
        out = []
        for ev in [e for e in self.cdp.events if e.get("sessionId") == self.session]:
            text, url = screens._console_text(ev)
            if text and (not url or url.startswith(base)):
                out.append(text[:300])
        self.cdp.events = [e for e in self.cdp.events if e.get("sessionId") != self.session]
        return out

    def close(self) -> None:
        self.cdp.events = [e for e in self.cdp.events if e.get("sessionId") != self.session]
        try:
            self.cdp.send("Target.disposeBrowserContext", {"browserContextId": self.ctx})
        except (RuntimeError, TimeoutError, OSError):
            pass


def crop(rects: list[dict], vw: int, vh: int, scroll: dict, pad: int = 12) -> dict | None:
    """A screenshot clip (page coordinates) around the given viewport boxes, kept on screen."""
    rects = [r for r in rects if r and r["w"] > 0 and r["h"] > 0]
    if not rects:
        return None
    x0 = max(0.0, min(r["x"] for r in rects) - pad)
    y0 = max(0.0, min(r["y"] for r in rects) - pad)
    x1 = min(float(vw), max(r["x"] + r["w"] for r in rects) + pad)
    y1 = min(float(vh), max(r["y"] + r["h"] for r in rects) + pad)
    if x1 - x0 < 2 or y1 - y0 < 2:
        return None
    return {"x": x0 + scroll["x"], "y": y0 + scroll["y"], "width": x1 - x0, "height": y1 - y0, "scale": 1}


def tooltip_metrics(tip: dict) -> None:
    """Smallest font and lowest contrast over the tooltip's text pieces (in place)."""
    styles = tip.pop("styles", None) or []
    tip["overlaps"] = text_overlaps(styles)
    fonts = [s["font_px"] for s in styles if s.get("font_px")]
    tip["font_px"] = min(fonts) if fonts else None
    worst_c, worst_t = None, ""
    for s in styles:
        c = contrast(s["color"], s["bgs"])
        if c is not None and (worst_c is None or c < worst_c):
            worst_c, worst_t = c, f"{s['text']!r}: {s['color']} on {s['bgs'][-1] if s['bgs'] else '?'}"
    tip["contrast"], tip["contrast_text"] = worst_c, worst_t


def audit_page(cdp: screens.CDP, base: str, page_file: str, query: str, label: str, width: int, height: int,
               out: Path, args, counter: list[int]) -> list[dict]:
    url = base + page_file + query
    p = Page(cdp, url, width, height, args.theme, args.wait)
    records: list[dict] = []
    skipped: Counter = Counter()
    folder = out / f"{label.replace('.html', '').replace('?', '-').replace('=', '-').replace('&', '-')}-{width}"
    try:
        found = p.eval(f"__ua.find({args.max_targets}, {args.grid})")
        p.console_errors(base)  # errors from loading belong to tools/screens.py, not to a hover
        print(f"  {label} {width}x{height}: {found['kept']} of {found['total']} targets, {found['charts']} charts, "
              f"{found['items']} hovers", flush=True)
        for i in range(found["items"]):
            if args.limit and i >= args.limit:
                break
            prep = p.eval(f"__ua.prep({i})")
            if not prep or not prep.get("ok") or prep.get("iframe"):
                skipped[(prep or {}).get("why") or "iframe"] += 1
                continue
            neutral = p.eval("__ua.neutral()")
            p.point(neutral["x"], neutral["y"])
            p.cdp.drain(0.05)
            p.eval("__ua.arm()")
            x, y = prep["x"], prep["y"]
            p.point(x, y)
            m = None
            deadline = time.monotonic() + args.tip_wait
            while True:
                p.cdp.drain(0.06)
                m = p.eval(f"__ua.measure({i}, {x}, {y})")
                if (m.get("tooltip") or {}).get("kind") == "dom" or time.monotonic() > deadline:
                    break
            if (m.get("tooltip") or {}).get("kind") == "dom":
                p.cdp.drain(0.08)  # let it finish drawing, then measure again
                m = p.eval(f"__ua.measure({i}, {x}, {y})")
            counter[0] += 1
            n = len(records) + 1
            rec = {
                "n": n, "page": page_file, "query": query, "page_label": label, "url": url,
                "size": f"{width}x{height}", "width": width, "height": height,
                "input": "touch" if p.touch else "mouse", "source": prep["src"], "why": prep["why"],
                "selector": prep["selector"], "hit": prep.get("hit", ""), "thing": prep.get("thing") or prep["selector"],
                "key": prep["selector"] + ("@" + prep["cell"] if prep.get("cell") else "|" + (prep.get("label") or "")[:60]),
                "label": prep.get("label") or "", "term": (m.get("tooltip") or {}).get("term") or prep.get("term") or "", "target_rect": prep["rect"], "point": {"x": x, "y": y},
                "unreachable": bool(prep.get("unreachable")), "tooltip": m.get("tooltip"),
                "inside_viewport": None, "overlaps_target": None, "covers_cursor": None, "sticky": False,
            }
            tip = rec["tooltip"]
            shot_rects = [prep["rect"]]
            if tip and tip.get("kind") == "dom":
                tooltip_metrics(tip)
                r = tip["rect"]
                rec["inside_viewport"] = inside(r, {"x": 0, "y": 0, "w": width, "h": height})
                rec["overlaps_target"] = overlap_area(r, prep["rect"]) > 0
                rec["covers_cursor"] = contains_point(r, x, y)
                shot_rects.append(r)
            clip = crop(shot_rects, m["viewport"]["w"], m["viewport"]["h"], m["scroll"])
            if clip and not args.no_pictures:
                path = folder / f"{n}.png"
                try:
                    p.shot(clip, path)
                    rec["screenshot"] = str(path)
                except (RuntimeError, TimeoutError) as e:
                    rec["screenshot"] = None
                    rec["screenshot_problem"] = str(e)
            # leave, then check the tooltip went away
            p.point(neutral["x"], neutral["y"])
            if tip and tip.get("kind") == "dom":
                p.cdp.drain(args.leave_wait)
                rec["sticky"] = bool(p.eval("__ua.still()"))
            rec["console_errors"] = p.console_errors(base)
            if m.get("href") and m["href"] != p.eval("__ua.href"):
                rec["navigated_to"] = m["href"]
            here = p.eval("location.href")
            if here != url and not here.startswith(url + "#"):
                rec["navigated_to"] = here
                p.load()
                p.eval(f"__ua.find({args.max_targets}, {args.grid})")
            rec["flags"] = record_flags(rec)
            records.append(rec)
    finally:
        p.close()
        if skipped:
            print(f"    not hovered: {dict(skipped)}", flush=True)
            args.skipped.append({"page": label, "size": f"{width}x{height}", "not_hovered": dict(skipped)})
    return records


def pick_symbol(base: str) -> str:
    """The largest stock holding (not the S&P 500 fund) in the site's payload, for holding.html?s=."""
    try:
        with urllib.request.urlopen(base + "data/portfolio.json", timeout=10) as f:
            data = json.load(f)
        quotes = {q.get("symbol"): q for q in (data.get("quotes") or {}).get("items", [])} if isinstance(data.get("quotes"), dict) else {}
        best, best_v = "", -1.0
        for h in data.get("holdings") or []:
            if h.get("symbol") in (None, "SPY"):
                continue
            # the payload keeps amounts as strings ("16", "352.27")
            shares = sum(float(l.get("remaining") or l.get("shares") or 0) for l in h.get("lots") or [])
            price = float((quotes.get(h["symbol"]) or {}).get("price") or 0)
            if shares * price > best_v:
                best, best_v = h["symbol"], shares * price
        return best
    except (OSError, ValueError, KeyError, TypeError):
        return ""


def plan_runs(pages: list[tuple[str, str]], panels: list[str], symbol: str, only_page: str | None,
              only_size: int | None) -> list[tuple[str, str, str, int, int]]:
    """(file, query, label, width, height) for every page run."""
    runs = []
    if only_page:
        only_page = only_page if only_page.endswith(".html") else only_page + ".html"
        if only_page not in [p for p, _ in pages]:
            pages = pages + [(only_page, "")]
    for name, query in pages:
        if only_page and name != only_page:
            continue
        q = fill_query(query, symbol)
        if name in TV_PAGES:
            if only_size and only_size != TV_SIZE[0]:
                continue
            for panel in (panels if name == "tv.html" and panels else [""]):
                qp = f"?panel={panel}" if panel else ""
                runs.append((name, qp, name + qp, *TV_SIZE))
        else:
            for w, h in WEB_SIZES:
                if only_size and only_size != w:
                    continue
                runs.append((name, q, name + q, w, h))
    return runs


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--base", help="site address to audit, ending in / (default: serve web/ on a free port)")
    ap.add_argument("--page", help="one page, e.g. allocation or tv.html (may be a page not in docs/addresses.md)")
    ap.add_argument("--size", type=int, choices=(1440, 390, 1920), help="one width only")
    ap.add_argument("--out", default=str(DEFAULT_OUT), help=f"output folder (default {DEFAULT_OUT})")
    ap.add_argument("--chromium", help="path to Chromium or Chrome (default: CHROME_PATH, then the PATH)")
    ap.add_argument("--no-sandbox", action="store_true", help="start Chromium with --no-sandbox (CI runners)")
    ap.add_argument("--theme", choices=("light", "dark"), default="light")
    ap.add_argument("--symbol", help="holding for holding.html?s= (default: the largest stock holding)")
    ap.add_argument("--grid", type=int, default=5, help="points per side of the grid over each chart (default 5)")
    ap.add_argument("--max-targets", type=int, default=600, help="most targets per page and size (default 600)")
    ap.add_argument("--limit", type=int, default=0, help="most hovers per page and size, 0 for all (quick runs)")
    ap.add_argument("--wait", type=float, default=1.5, help="seconds to let a page draw after it loads")
    ap.add_argument("--tip-wait", type=float, default=0.35, help="seconds to wait for a tooltip to show")
    ap.add_argument("--leave-wait", type=float, default=0.25, help="seconds to wait for a tooltip to go away")
    ap.add_argument("--no-pictures", action="store_true", help="skip the cropped pictures")
    args = ap.parse_args(argv)
    args.skipped = []

    out = Path(args.out).expanduser().resolve()
    out.mkdir(parents=True, exist_ok=True)
    for old in out.glob("*-[0-9]*/*.png"):
        old.unlink()
    for d in out.glob("*-[0-9]*"):
        if d.is_dir() and not any(d.iterdir()):
            d.rmdir()

    pages = pages_from_addresses(ADDRESSES.read_text(encoding="utf-8"))
    server = None
    if args.base:
        base = args.base if args.base.endswith("/") else args.base + "/"
    else:
        server, base = screens.serve(WEB)
    meta = {"base": base, "started": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "theme": args.theme, "grid": args.grid,
            "problems": [], "pages": []}
    chromium = screens.find_chromium(args.chromium)
    if not chromium:
        print("no Chromium or Chrome found: install one, or pass --chromium PATH", file=sys.stderr)
        return screens.EXIT_PROBLEM
    profile = out / "chromium-profile"
    proc = cdp = None
    records: list[dict] = []
    try:
        proc, ws = screens.start_browser(chromium, profile, args.no_sandbox)
        cdp = screens.CDP(ws)
        wants_tv = (not args.page or args.page in ("tv", "tv.html")) and args.size in (None, TV_SIZE[0])
        panels = []
        if wants_tv:
            tv_html = (WEB / "tv.html").read_text(encoding="utf-8") if (WEB / "tv.html").exists() else ""
            panels = screens.tv_panels(tv_html, screens.discover_tv_ids(cdp, base, args.wait))
        symbol = args.symbol or pick_symbol(base)
        runs = plan_runs(pages, panels, symbol, args.page, args.size)
        counter = [0]
        for name, query, label, w, h in runs:
            try:
                recs = audit_page(cdp, base, name, query, label, w, h, out, args, counter)
            except (RuntimeError, TimeoutError, OSError, KeyError, TypeError) as e:
                meta["problems"].append(f"{label} {w}x{h}: {e}")
                print(f"  {label} {w}x{h}: could not audit: {e}", file=sys.stderr, flush=True)
                continue
            records.extend(recs)
            meta["pages"].append({"page": label, "size": f"{w}x{h}", "hovers": len(recs)})
    except (RuntimeError, TimeoutError, OSError) as e:
        meta["problems"].append(f"audit stopped: {e}")
        print(f"audit stopped: {e}", file=sys.stderr)
    finally:
        if cdp:
            cdp.close()
        if proc:
            proc.terminate()
            try:
                proc.wait(10)
            except subprocess.TimeoutExpired:
                proc.kill()
        if server:
            server.shutdown()
        shutil.rmtree(profile, ignore_errors=True)

    by_page: dict[str, list[dict]] = defaultdict(list)
    for r in records:
        by_page[r["page_label"]].append(r)
    for recs in by_page.values():
        cross_flags(recs)
    for r in records:
        r["flags"].sort(key=flag_rank)
    meta["not_hovered"] = args.skipped
    meta["finished"] = time.strftime("%Y-%m-%dT%H:%M:%S%z")
    meta["summary"] = summarize(records)
    (out / "report.json").write_text(json.dumps({"meta": meta, "flag_rules": FLAG_RULES, "hovers": records}, indent=1),
                                     encoding="utf-8")
    (out / "report.md").write_text(markdown(records, meta), encoding="utf-8")
    total = sum(len(r["flags"]) for r in records)
    print(f"\n{len(records)} hovers, {total} flags. Report: {out / 'report.md'} and {out / 'report.json'}")
    for key, s in meta["summary"].items():
        print(f"  {key:44} {s['hovers']:5} hovers {s['flags']:5} flags  {s['by_kind']}")
    if meta["problems"] and not records:
        return screens.EXIT_PROBLEM
    return 1 if total else 0


if __name__ == "__main__":
    sys.exit(main())
