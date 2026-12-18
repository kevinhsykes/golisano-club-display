#!/usr/bin/env python3
"""Screenshot every page and every TV panel, so a change can be checked by eye before it merges.

    python3 tools/screens.py                     # everything, into screens-out/
    python3 tools/screens.py --only tv           # TV pages only (tv.html panels, board.html)
    python3 tools/screens.py --page index        # one page
    python3 tools/screens.py --chromium /path/to/chrome --out shots/

What it takes:
- TV pages (tv.html, board.html) are fixed 1920x1080 screens, so they are taken only at 1920x1080.
  tv.html is taken once per panel (`tv.html?panel=NAME`). The panel list is read from tv.html
  itself: every `id="p-NAME"` or `id="s-NAME"`, the panels the page builds while it runs (the
  holdings pages h1, h2, ...), and every `?panel=NAME` the page documents (months).
- Every other `web/*.html` page at 1440x900 (laptop) and 390x844 (phone), light and dark, as a full
  page (the whole scroll height).
- Pages that read `?amounts=` (tv, index, trades) are also taken with `?amounts=hide` (percentages
  only).

It also measures the top bar of every web page (layout_problems): at every size above and at
1180 and 1280 wide, the 10 page links are fully visible or folded into the Menu button, nothing is
cut off, the page never scrolls sideways, and the line under the bar starts with "Saved prices, not
a live feed" (README, "Display rules"; decision D7), even before the data loads. At 390 wide it
opens the Menu by keyboard and closes it with Escape (MENU_CHECK). On day.html, light and dark at 390
and 1440, it checks the month grid in every month: contrast, cell overflow and the T/D/E marks, and the arrow
keys and focus (DAYGRID_CHECK).

It prints a table: file, page, size, and any console errors or layout problems. Build the payload
first (`python3 build.py`), because the pages read web/data/portfolio.json.

Exit code: 0 all good, 1 a page logged a console error or failed a layout check, 2 a screenshot
could not be taken (no browser, a page timed out). The checks workflow fails a pull request only on 1.

Standard library only. It needs Chromium or Google Chrome: found on the PATH, or given with
--chromium or the CHROME_PATH variable. Snap Chromium cannot write to /tmp, so the browser profile
lives inside the output folder (keep that folder under your home directory with snap).
"""
from __future__ import annotations

import argparse
import base64
import functools
import http.server
import json
import os
import re
import shutil
import socket
import struct
import subprocess
import sys
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WEB = ROOT / "web"

TV_PAGES = ("tv.html", "board.html")  # fixed 1920x1080 screens
TV_SIZE = (1920, 1080)
WEB_SIZES = ((1440, 900), (390, 844))
THEMES = ("light", "dark")
MAX_PAGE_HEIGHT = 16000  # a runaway page still gives a picture, not a crash
BROWSERS = ("chromium", "chromium-browser", "google-chrome", "google-chrome-stable", "chrome")

EXIT_OK, EXIT_CONSOLE, EXIT_PROBLEM = 0, 1, 2

NOTICE = "Saved prices, not a live feed"  # web/core.js SAVED_NOTICE (decision D7)
NAV_LINKS = 10                             # web/site.js PAGES
CHECK_WIDTHS = ((1180, 800), (1280, 800))  # layout-only sizes: no picture (1180 is the widest Menu-free size)
BAR_MAX_HEIGHT = 72                        # one row; taller means the bar wrapped


# ---------------------------------------------------------------------------------------------
# What to take (pure functions; test/test_screens.py covers them without a browser)

PANEL_ID = re.compile(r'''\bid\s*=\s*["'](?:p|s)-([a-z0-9][a-z0-9-]*)["']''', re.I)
PANEL_PARAM = re.compile(r"\?panel=([a-z0-9][a-z0-9-]*)", re.I)
AMOUNTS_PARAM = re.compile(r"""get\(\s*['"]amounts['"]\s*\)""")  # the page reads ?amounts=
DOM_PANEL_ID = re.compile(r"^(?:p|s)-([a-z0-9][a-z0-9-]*)$", re.I)


def tv_panels(html: str, dom_ids: list[str] | None = None) -> list[str]:
    """Panel names for tv.html?panel=NAME, in page order.

    html: the tv.html source. dom_ids: element ids found in the running page, which add the panels
    the page builds itself (holdings pages). Names documented as `?panel=NAME` (months) come last.
    """
    names: list[str] = []

    def add(name: str) -> None:
        name = name.lower()
        if name not in names:
            names.append(name)

    for i in dom_ids or []:
        m = DOM_PANEL_ID.match(i)
        if m:
            add(m.group(1))
    for name in PANEL_ID.findall(html):
        add(name)
    for name in PANEL_PARAM.findall(html):
        add(name)
    return names


@dataclass(frozen=True)
class Shot:
    file: str          # PNG file name in the output folder
    page: str          # e.g. tv.html
    query: str         # e.g. ?panel=h1&amounts=hide ("" for none)
    width: int
    height: int
    theme: str         # light | dark
    full_page: bool    # True: the whole scroll height; False: exactly the screen
    panel: str = ""    # tv.html panel name

    @property
    def url_path(self) -> str:
        return self.page + self.query

    @property
    def label(self) -> str:
        return self.url_path if self.query else self.page


def _query(**params: str) -> str:
    parts = [f"{k}={v}" for k, v in params.items() if v]
    return "?" + "&".join(parts) if parts else ""


def plan(pages: dict[str, str], panels: list[str], only: str | None = None,
         page: str | None = None) -> list[Shot]:
    """Every screenshot to take.

    pages: {file name: html source} for web/*.html. panels: tv.html panel names (tv_panels).
    only: "tv" or "web" to take one kind. page: one page, by file name with or without .html.
    """
    if page:
        page = page if page.endswith(".html") else page + ".html"
    shots: list[Shot] = []
    for name in sorted(pages, key=lambda n: (n not in TV_PAGES, TV_PAGES.index(n) if n in TV_PAGES else 0, n)):
        if page and name != page:
            continue
        is_tv = name in TV_PAGES
        if only and only != ("tv" if is_tv else "web"):
            continue
        stem = name[:-5]
        modes = ["", "hide"] if AMOUNTS_PARAM.search(pages[name]) else [""]
        for amounts in modes:
            tail = "-amounts-hidden" if amounts else ""
            if is_tv:
                w, h = TV_SIZE
                for panel in (panels if name == "tv.html" else [""]):
                    file = f"{stem}{'-' + panel if panel else ''}{tail}.png"
                    shots.append(Shot(file, name, _query(panel=panel, amounts=amounts), w, h,
                                      "dark", False, panel))
            else:
                for w, h in WEB_SIZES:
                    for theme in THEMES:
                        file = f"{stem}-{w}x{h}-{theme}{tail}.png"
                        shots.append(Shot(file, name, _query(amounts=amounts), w, h, theme, True))
    return shots


# The top bar and the line under it, measured in the running page. null when the page has no top bar
# (TV pages, screens.html).
LAYOUT_MEASURE = r"""(() => {
  const bar = document.querySelector('header.topbar');
  if (!bar) return null;
  const shown = n => !!n && n.getClientRects().length > 0 && getComputedStyle(n).visibility !== 'hidden';
  const box = n => n.getBoundingClientRect();
  const nav = bar.querySelector('.nav'), btn = document.getElementById('menu-btn');
  const brand = box(bar.querySelector('.brand')), tools = box(bar.querySelector('.tools'));
  const width = document.documentElement.clientWidth;
  const links = nav ? [...nav.querySelectorAll('a')] : [];
  const inline = shown(nav) && !shown(btn);
  // Cut off: hidden, under the brand or the tools, past the window, or past the nav's own edge (a nav
  // that scrolls or clips hides its last links without overlapping anything).
  const navBox = nav ? box(nav) : null;
  const cut = a => { const b = box(a), t = a.querySelector('.nav-t') || a;
    return !shown(a) || b.left < Math.max(0, brand.right, navBox.left) - 0.5 || b.right > Math.min(width, tools.left, navBox.right) + 0.5
      || t.scrollWidth > t.clientWidth + 1; };
  const alarm = document.getElementById('alarm');
  return {
    width, pageWidth: document.documentElement.scrollWidth, barHeight: Math.round(box(bar).height),
    mode: inline ? 'inline' : shown(btn) ? 'menu' : 'none', links: links.length,
    clipped: inline ? links.filter(cut).map(a => (a.querySelector('.nav-t') || a).textContent.trim()) : [],
    menuAria: btn ? [btn.getAttribute('aria-controls') === nav?.id, btn.hasAttribute('aria-expanded'), !!btn.textContent.trim() || !!btn.getAttribute('aria-label')].every(Boolean) : false,
    notice: (document.getElementById('notice-text') || document.getElementById('notice-line') || {}).textContent || '',
    alarm: shown(alarm) ? alarm.textContent : null,
  };
})()"""

# Opens the Menu with the keyboard (Enter on the focused button), then closes it with Escape.
MENU_CHECK = r"""(async () => {
  const btn = document.getElementById('menu-btn'), nav = document.getElementById('site-nav');
  if (!btn || !nav) return 'no Menu button or page list';
  const tick = () => new Promise(r => setTimeout(r, 50));
  btn.focus();
  btn.click();  // Enter or Space on a focused <button> fires click; synthetic key events would not
  await tick();
  if (btn.getAttribute('aria-expanded') !== 'true' || !nav.getClientRects().length) return 'Menu did not open';
  if (!nav.contains(document.activeElement)) return 'opening the Menu did not move focus into the page list';
  const cur = nav.querySelector('[aria-current="page"]');
  if (!cur) return 'the page list does not mark the current page (aria-current)';
  document.activeElement.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }));
  await tick();
  if (btn.getAttribute('aria-expanded') !== 'false' || nav.getClientRects().length) return 'Escape did not close the Menu';
  if (document.activeElement !== btn) return 'Escape did not return focus to the Menu button';
  btn.click(); await tick();
  document.querySelector('main').dispatchEvent(new MouseEvent('click', { bubbles: true }));
  await tick();
  if (btn.getAttribute('aria-expanded') !== 'false') return 'a click outside did not close the Menu';
  return '';
})()"""


# day.html's month grid (decision D2 spike, PR #134 council): every line printed on a coloured day keeps
# 4.5:1 contrast, nothing spills out of a cell or hides under the T/D/E marks, and the arrow keys work
# from the focused cell, keep the keyboard on the grid and leave the page scrolling alone elsewhere.
DAYGRID_CHECK = r"""(async () => {
  const tick = () => new Promise(r => setTimeout(r, 80));
  const grid = () => document.querySelector('#month .mg');
  if (!grid()) return 'no month grid on day.html';
  const cv = document.createElement('canvas'); cv.width = cv.height = 1;
  const g = cv.getContext('2d', { willReadFrequently: true });
  const rgb = c => { g.clearRect(0, 0, 1, 1); g.fillStyle = '#000'; g.fillStyle = c; g.fillRect(0, 0, 1, 1); return [...g.getImageData(0, 0, 1, 1).data]; };
  const lum = c => c.slice(0, 3).map(v => { v /= 255; return v <= .03928 ? v / 12.92 : ((v + .055) / 1.055) ** 2.4; }).reduce((a, v, k) => a + v * [.2126, .7152, .0722][k], 0);
  const ratio = (a, b) => { const [x, y] = [lum(a), lum(b)].sort((p, q) => q - p); return (x + .05) / (y + .05); };
  const ink = el => { const r = document.createRange(); r.selectNodeContents(el); return r.getBoundingClientRect(); };
  const hit = (a, b) => a.width && b.width && a.left < b.right && b.left < a.right && a.top < b.bottom && b.top < a.bottom;
  const name = el => (el.getAttribute('aria-label') || '').split(':')[0];
  const out = [];
  const measure = () => { for (const el of grid().querySelectorAll('.c:not(.out)')) {
    const R = el.getBoundingClientRect(), mk = el.querySelector('.mk')?.getBoundingClientRect();
    for (const sel of ['.n', '.r', '.s', '.av']) {
      const t = el.querySelector(sel);
      if (!t || !t.getClientRects().length) continue;
      const r = ink(t);
      if (!r.width) continue;   // an empty label (a day still to come)
      if (r.left < R.left - .5 || r.right > R.right + .5 || r.top < R.top - .5 || r.bottom > R.bottom + .5) out.push(`${name(el)}: ${sel} spills out of its cell`);
      if (mk && sel !== '.s' && hit(r, mk)) out.push(`${name(el)}: the T/D/E marks cover ${sel}`);
      if (el.matches('a.c.day')) {
        const c = ratio(rgb(getComputedStyle(t).color), rgb(getComputedStyle(el).backgroundColor));
        if (c < 4.5) out.push(`${name(el)}: ${sel} contrast ${c.toFixed(2)}:1, under 4.5:1`);
      }
    }
  } };
  const report = () => [...new Set(out)].slice(0, 6).join('; ');
  const shown = () => document.querySelector('#month .mchips [aria-pressed="true"]')?.dataset.m;
  const months = [...document.querySelectorAll('#month .mchips button')].map(b => b.dataset.m);
  if (months.length < 2) return `the month grid needs two saved months to check, found ${months.length}`;
  for (const m of months) {   // every month: the first has the longest label (before the statement), others the marks
    document.querySelector(`#month .mchips [data-m="${m}"]`).click(); await tick();
    if (shown() !== m) return `the ${m} month chip did not show ${m} (shows ${shown()})`;
    measure();
  }
  if (out.length) return report();
  document.querySelector(`#month .mchips [data-m="${months.at(-1)}"]`).click(); await tick();
  const day = () => new URL(location).searchParams.get('d');
  const press = (el, key) => el.dispatchEvent(new KeyboardEvent('keydown', { key, bubbles: true }));
  const before = day();
  press(document.body, 'ArrowDown'); await tick();
  if (day() !== before) return 'the down arrow outside the grid changed the day (it should scroll the page)';
  document.getElementById('m-prev').click(); await tick();
  if (shown() !== months.at(-2)) return `the previous-month button did not show ${months.at(-2)}`;
  const saved = [...grid().querySelectorAll('a.c.day')].map(a => a.dataset.ymd).sort();
  const cell = grid().querySelector('a.c.day');   // the month's first saved day: a week later is in the same month
  if (!cell) return `no saved day in ${months.at(-2)}`;
  const from = cell.dataset.ymd;
  const t = new Date(`${from}T12:00:00Z`); t.setUTCDate(t.getUTCDate() + 7);
  const want = saved.filter(d => d > from && d <= t.toISOString().slice(0, 10)).at(-1);
  cell.focus(); press(cell, 'ArrowDown'); await tick();
  const now = day();
  if (now !== want) return `the down arrow on ${from} chose ${now}, not ${want} (a week after the focused cell)`;
  const f = document.activeElement;
  if (!f?.matches('.mg a.c.day[aria-current="date"]') || !f.href.includes(`d=${now}`)) return 'after the down arrow the keyboard focus left the chosen cell';
  // the day before the newest, then the right arrow on Newest: that button goes, so the keyboard lands on Next
  document.querySelector(`#month .mchips [data-m="${months.at(-1)}"]`).click(); await tick();
  const days = [...grid().querySelectorAll('a.c.day')];
  if (days.length > 1) {
    days.at(-2).click(); await tick();
    const nb = document.getElementById('newest');
    if (!nb) return 'no Newest button on the day before the newest';
    nb.focus(); press(nb, 'ArrowRight'); await tick();
    if (document.activeElement?.id !== 'next') return `after the right arrow on Newest the keyboard is on ${document.activeElement?.id || document.activeElement?.tagName}, not Next`;
  }
  return '';
})()"""


def layout_problems(m: dict | None) -> list[str]:
    """Problems in one LAYOUT_MEASURE result (pure; test/test_screens.py covers it)."""
    if not m:
        return []
    out = []
    w = m["width"]
    if m["pageWidth"] > w + 1:
        out.append(f"page is {m['pageWidth']}px wide in a {w}px window (it scrolls sideways)")
    if m["barHeight"] > BAR_MAX_HEIGHT:
        out.append(f"top bar is {m['barHeight']}px tall at {w}px wide (it wrapped)")
    if m["links"] != NAV_LINKS:
        out.append(f"top bar has {m['links']} page links, not {NAV_LINKS}")
    if m["mode"] == "none":
        out.append(f"at {w}px wide neither the page links nor the Menu button show")
    if m["mode"] == "inline" and m["clipped"]:
        out.append(f"page links cut off at {w}px wide: {', '.join(m['clipped'])}")
    if m["mode"] == "menu" and not m["menuAria"]:
        out.append("Menu button lacks aria-controls, aria-expanded or a name")
    if not m["notice"].startswith(NOTICE):
        out.append(f"line under the top bar does not start with \"{NOTICE}\": \"{m['notice'][:80]}\"")
    if m["alarm"] is not None and not m["alarm"].startswith(NOTICE):
        out.append(f"alarm banner does not start with \"{NOTICE}\"")
    return out


def check_layout(cdp: CDP, session: str) -> list[str]:
    r = cdp.send("Runtime.evaluate", {"expression": LAYOUT_MEASURE, "returnByValue": True}, session)
    return layout_problems(r.get("result", {}).get("value"))


def check_menu(cdp: CDP, session: str, script: str = MENU_CHECK) -> list[str]:
    r = cdp.send("Runtime.evaluate", {"expression": script, "returnByValue": True, "awaitPromise": True}, session)
    v = r.get("result", {}).get("value")
    if v is None:
        return [f"the check did not answer: {r.get('exceptionDetails', {}).get('text', 'no value')}"]
    return [v] if v else []


PAGE_CHECKS = {"menu": MENU_CHECK, "daygrid": DAYGRID_CHECK}


def layout_plan(pages: dict[str, str], page: str | None = None) -> list[Shot]:
    """Extra layout-only checks (no picture): each web page at CHECK_WIDTHS, the line under the bar
    before any data (?data= a missing file), and the Menu by keyboard at phone width."""
    if page:
        page = page if page.endswith(".html") else page + ".html"
    names = [n for n in sorted(pages) if n not in TV_PAGES and (not page or n == page)]
    out = [Shot("", n, "", w, h, "light", False) for n in names for w, h in CHECK_WIDTHS]
    if "index.html" in names:
        out.append(Shot("", "index.html", "?data=data/missing.json", 1440, 900, "light", False, "no-data"))
        out.append(Shot("", "index.html", "", 390, 844, "light", False, "menu"))
    if "day.html" in names:
        out += [Shot("", "day.html", "", w, h, th, False, "daygrid") for w, h in ((390, 844), (1440, 900)) for th in ("light", "dark")]
    return out


def find_chromium(given: str | None = None) -> str | None:
    for candidate in (given, os.environ.get("CHROME_PATH")):
        if candidate:
            return candidate if (Path(candidate).exists() or shutil.which(candidate)) else None
    for name in BROWSERS:
        path = shutil.which(name)
        if path:
            return path
    return None


def png_size(data: bytes) -> tuple[int, int]:
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        return (0, 0)
    return struct.unpack(">II", data[16:24])


# ---------------------------------------------------------------------------------------------
# A local web server for web/

class QuietHandler(http.server.SimpleHTTPRequestHandler):
    def end_headers(self):
        self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def log_message(self, *args):
        pass

    def do_GET(self):
        if self.path.split("?")[0] == "/favicon.ico" and not (WEB / "favicon.ico").exists():
            self.send_response(204)  # the browser asks for it on every page; the site has none
            self.end_headers()
            return
        super().do_GET()


def serve(directory: Path) -> tuple[http.server.ThreadingHTTPServer, str]:
    handler = functools.partial(QuietHandler, directory=str(directory))
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, f"http://127.0.0.1:{server.server_address[1]}/"


# ---------------------------------------------------------------------------------------------
# A small Chrome DevTools Protocol client over a WebSocket (standard library only)

class CDP:
    def __init__(self, ws_url: str, timeout: float = 30):
        m = re.match(r"ws://([^:/]+):(\d+)(/.*)", ws_url)
        if not m:
            raise RuntimeError(f"unexpected DevTools address {ws_url}")
        host, port, path = m.group(1), int(m.group(2)), m.group(3)
        self.sock = socket.create_connection((host, port), timeout=timeout)
        key = base64.b64encode(os.urandom(16)).decode()
        self.sock.sendall((f"GET {path} HTTP/1.1\r\nHost: {host}:{port}\r\nUpgrade: websocket\r\n"
                           f"Connection: Upgrade\r\nSec-WebSocket-Key: {key}\r\n"
                           "Sec-WebSocket-Version: 13\r\n\r\n").encode())
        head = b""
        while b"\r\n\r\n" not in head:
            chunk = self.sock.recv(4096)
            if not chunk:
                raise RuntimeError("DevTools closed the connection")
            head += chunk
        if b" 101 " not in head.split(b"\r\n", 1)[0]:
            raise RuntimeError("DevTools refused the WebSocket: " + head.split(b"\r\n", 1)[0].decode())
        self.buf = head.split(b"\r\n\r\n", 1)[1]
        self.next_id = 0
        self.events: list[dict] = []

    def _read(self, n: int) -> bytes:
        while len(self.buf) < n:
            chunk = self.sock.recv(max(65536, n - len(self.buf)))
            if not chunk:
                raise RuntimeError("DevTools closed the connection")
            self.buf += chunk
        out, self.buf = self.buf[:n], self.buf[n:]
        return out

    def _send_frame(self, opcode: int, payload: bytes) -> None:
        head = bytes([0x80 | opcode])
        n = len(payload)
        if n < 126:
            head += bytes([0x80 | n])
        elif n < 65536:
            head += bytes([0x80 | 126]) + struct.pack(">H", n)
        else:
            head += bytes([0x80 | 127]) + struct.pack(">Q", n)
        mask = os.urandom(4)
        self.sock.sendall(head + mask + bytes(b ^ mask[i % 4] for i, b in enumerate(payload)))

    def _recv_message(self) -> dict:
        data = b""
        while True:
            b1, b2 = self._read(2)
            opcode, n = b1 & 0x0F, b2 & 0x7F
            if n == 126:
                n = struct.unpack(">H", self._read(2))[0]
            elif n == 127:
                n = struct.unpack(">Q", self._read(8))[0]
            mask = self._read(4) if b2 & 0x80 else None
            payload = self._read(n)
            if mask:
                payload = bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
            if opcode == 0x8:
                raise RuntimeError("DevTools closed the connection")
            if opcode == 0x9:
                self._send_frame(0xA, payload)
                continue
            if opcode in (0x0, 0x1, 0x2):
                data += payload
                if b1 & 0x80:
                    return json.loads(data)

    def send(self, method: str, params: dict | None = None, session: str | None = None,
             timeout: float = 30) -> dict:
        self.next_id += 1
        msg = {"id": self.next_id, "method": method, "params": params or {}}
        if session:
            msg["sessionId"] = session
        self._send_frame(0x1, json.dumps(msg).encode())
        deadline = time.monotonic() + timeout
        while True:
            self.sock.settimeout(max(0.1, deadline - time.monotonic()))
            try:
                reply = self._recv_message()
            except socket.timeout:
                raise TimeoutError(f"{method}: no answer in {timeout:.0f}s") from None
            if reply.get("id") == self.next_id:
                if "error" in reply:
                    raise RuntimeError(f"{method}: {reply['error'].get('message')}")
                return reply.get("result", {})
            if "method" in reply:
                self.events.append(reply)

    def wait_for(self, match, timeout: float) -> dict | None:
        """The first queued or incoming event for which match(event) is true, or None at timeout."""
        deadline = time.monotonic() + timeout
        while True:
            for i, ev in enumerate(self.events):
                if match(ev):
                    return self.events.pop(i)
            left = deadline - time.monotonic()
            if left <= 0:
                return None
            self.sock.settimeout(left)
            try:
                msg = self._recv_message()
            except socket.timeout:
                return None
            if "method" in msg:
                self.events.append(msg)

    def drain(self, seconds: float) -> None:
        self.wait_for(lambda ev: False, seconds)

    def close(self) -> None:
        try:
            self.sock.close()
        except OSError:
            pass


@dataclass
class Result:
    shot: Shot
    image: tuple[int, int] = (0, 0)
    errors: list[str] = field(default_factory=list)   # console errors from this site: fail
    layout: list[str] = field(default_factory=list)   # layout_problems / MENU_CHECK: fail
    notes: list[str] = field(default_factory=list)    # other sites' errors and skipped panels
    problem: str = ""                                  # the screenshot could not be taken


def start_browser(chromium: str, profile: Path, no_sandbox: bool) -> tuple[subprocess.Popen, str]:
    profile.mkdir(parents=True, exist_ok=True)
    port_file = profile / "DevToolsActivePort"
    port_file.unlink(missing_ok=True)
    args = [chromium, "--headless=new", "--remote-debugging-port=0", f"--user-data-dir={profile}",
            "--no-first-run", "--no-default-browser-check", "--hide-scrollbars", "--mute-audio",
            "--disable-extensions", "--disable-background-networking", "--force-color-profile=srgb",
            "about:blank"]
    if no_sandbox:
        args.insert(1, "--no-sandbox")
    log = open(profile / "chromium.log", "wb")
    proc = subprocess.Popen(args, stdout=log, stderr=log, stdin=subprocess.DEVNULL)
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        if port_file.exists():
            lines = port_file.read_text().split()
            if len(lines) >= 2:
                return proc, f"ws://127.0.0.1:{lines[0]}{lines[1]}"
        if proc.poll() is not None:
            break
        time.sleep(0.1)
    proc.kill()
    tail = (profile / "chromium.log").read_text(errors="replace")[-800:]
    raise RuntimeError(f"{chromium} did not start (log tail):\n{tail}")


def _console_text(ev: dict) -> tuple[str, str]:
    """(message, url) for a console error event, or ("", "") when the event is not one."""
    p = ev.get("params", {})
    if ev["method"] == "Runtime.consoleAPICalled" and p.get("type") in ("error", "assert"):
        parts = [a.get("value") if "value" in a else a.get("description", a.get("type", "")) for a in p.get("args", [])]
        frames = (p.get("stackTrace") or {}).get("callFrames") or [{}]
        return "console.error: " + " ".join(str(x) for x in parts), frames[0].get("url", "")
    if ev["method"] == "Runtime.exceptionThrown":
        d = p.get("exceptionDetails", {})
        text = (d.get("exception") or {}).get("description") or d.get("text", "exception")
        return "uncaught: " + text.splitlines()[0], d.get("url", "")
    if ev["method"] == "Log.entryAdded" and p.get("entry", {}).get("level") == "error":
        e = p["entry"]
        return f"{e.get('source', 'log')}: {e.get('text', '')} {e.get('url', '')}".strip(), e.get("url", "")
    return "", ""


def _settle(cdp: CDP, session: str, frame: str, wait: float) -> None:
    cdp.wait_for(lambda ev: ev.get("sessionId") == session and ev["method"] == "Page.loadEventFired", 20)
    cdp.wait_for(lambda ev: ev.get("sessionId") == session and ev["method"] == "Page.lifecycleEvent"
                 and ev["params"].get("frameId") == frame and ev["params"].get("name") == "networkIdle", 10)
    cdp.drain(wait)  # charts draw after the data arrives


def open_page(cdp: CDP, base: str, shot: Shot, wait: float) -> tuple[str, str]:
    """Open shot's page in a fresh browser context. Returns (context id, session id)."""
    ctx = cdp.send("Target.createBrowserContext")["browserContextId"]
    target = cdp.send("Target.createTarget", {"url": "about:blank", "browserContextId": ctx})["targetId"]
    session = cdp.send("Target.attachToTarget", {"targetId": target, "flatten": True})["sessionId"]
    for domain in ("Page", "Runtime", "Log"):
        cdp.send(f"{domain}.enable", session=session)
    cdp.send("Page.setLifecycleEventsEnabled", {"enabled": True}, session)
    cdp.send("Emulation.setDeviceMetricsOverride", {"width": shot.width, "height": shot.height,
             "deviceScaleFactor": 1, "mobile": shot.width < 600}, session)
    cdp.send("Emulation.setEmulatedMedia", {"features": [{"name": "prefers-color-scheme", "value": shot.theme}]}, session)
    frame = cdp.send("Page.navigate", {"url": base + shot.url_path}, session)["frameId"]
    _settle(cdp, session, frame, wait)
    return ctx, session


def take(cdp: CDP, base: str, shot: Shot, out: Path, wait: float) -> Result:
    res = Result(shot)
    ctx = session = None
    try:
        ctx, session = open_page(cdp, base, shot, wait)
        if shot.panel:
            shown = cdp.send("Runtime.evaluate", {"expression": (
                f"(() => {{ const n = document.getElementById('p-{shot.panel}') || document.getElementById('s-{shot.panel}');"
                " return !n || n.getClientRects().length > 0; })()"), "returnByValue": True}, session)
            if not shown.get("result", {}).get("value", True):
                res.notes.append(f"panel '{shot.panel}' is not in the rotation now (no data for it), no picture")
        if not res.notes:
            params = {"format": "png"}
            if shot.full_page:
                size = cdp.send("Page.getLayoutMetrics", session=session)["cssContentSize"]
                height = min(MAX_PAGE_HEIGHT, max(shot.height, int(size["height"])))
                params.update(captureBeyondViewport=True,
                              clip={"x": 0, "y": 0, "width": shot.width, "height": height, "scale": 1})
            data = base64.b64decode(cdp.send("Page.captureScreenshot", params, session, timeout=60)["data"])
            (out / shot.file).write_bytes(data)
            res.image = png_size(data)
        if shot.page not in TV_PAGES:
            res.layout = check_layout(cdp, session)
        cdp.drain(0.2)
    except (RuntimeError, TimeoutError, OSError, KeyError) as e:
        res.problem = str(e)
    finally:
        for ev in [e for e in cdp.events if e.get("sessionId") == session]:
            text, url = _console_text(ev)
            if text:
                (res.errors if (not url or url.startswith(base)) else res.notes).append(text[:300])
        cdp.events = [e for e in cdp.events if session is None or e.get("sessionId") != session]
        if ctx:
            try:
                cdp.send("Target.disposeBrowserContext", {"browserContextId": ctx})
            except (RuntimeError, TimeoutError, OSError):
                pass
    return res


def take_check(cdp: CDP, base: str, shot: Shot, wait: float) -> Result:
    """A layout-only check (layout_plan): no picture, and console errors are not collected (the
    no-data check fails to load its data on purpose)."""
    res = Result(shot)
    ctx = session = None
    try:
        ctx, session = open_page(cdp, base, shot, wait)
        script = PAGE_CHECKS.get(shot.panel)
        res.layout = check_menu(cdp, session, script) if script else check_layout(cdp, session)
    except (RuntimeError, TimeoutError, OSError, KeyError) as e:
        res.problem = str(e)
    finally:
        cdp.events = [e for e in cdp.events if session is None or e.get("sessionId") != session]
        if ctx:
            try:
                cdp.send("Target.disposeBrowserContext", {"browserContextId": ctx})
            except (RuntimeError, TimeoutError, OSError):
                pass
    return res


def discover_tv_ids(cdp: CDP, base: str, wait: float) -> list[str]:
    """Element ids that look like panels in the running tv.html (it builds the holdings pages)."""
    probe = Shot("", "tv.html", "", *TV_SIZE, "dark", False)
    ctx, session = open_page(cdp, base, probe, wait)
    try:
        r = cdp.send("Runtime.evaluate", {"expression": "[...document.querySelectorAll('[id^=\"p-\"],[id^=\"s-\"]')].map(n => n.id)",
                                          "returnByValue": True}, session)
        return list(r.get("result", {}).get("value") or [])
    finally:
        cdp.events = [e for e in cdp.events if e.get("sessionId") != session]
        cdp.send("Target.disposeBrowserContext", {"browserContextId": ctx})


# ---------------------------------------------------------------------------------------------
# Report

def _size(r: Result) -> str:
    s = f"{r.shot.width}x{r.shot.height}"
    if r.image != (0, 0) and r.image != (r.shot.width, r.shot.height):
        s += f" (picture {r.image[0]}x{r.image[1]})"
    return s


def _status(r: Result) -> str:
    if r.errors or r.layout:
        return "ERROR: " + " | ".join(r.errors + ["layout: " + x for x in r.layout])
    if r.problem:
        return "no picture: " + r.problem
    return "; ".join(r.notes) if r.notes else "none"


def text_table(results: list[Result]) -> str:
    rows = [("File", "Page", "Size", "Console errors and layout")]
    rows += [(r.shot.file if r.image != (0, 0) else "-",
              r.shot.label if r.shot.page in TV_PAGES else f"{r.shot.label} ({r.shot.theme})",
              _size(r), _status(r)) for r in results]
    widths = [max(len(row[i]) for row in rows) for i in range(3)]
    return "\n".join("  ".join(row[i].ljust(widths[i]) for i in range(3)) + "  " + row[3] for row in rows)


def markdown(results: list[Result], header: str) -> str:
    def cell(s: str) -> str:
        return s.replace("|", "\\|").replace("\n", " ")

    errors = sum(1 for r in results if r.errors)
    layout = sum(1 for r in results if r.layout)
    problems = sum(1 for r in results if r.problem and not r.errors)
    taken = sum(1 for r in results if r.image != (0, 0))
    lines = [f"## {header}", ""]
    lines.append(f"{taken} pictures taken. " + (f"**{errors} with console errors.** " if errors else "No console errors. ")
                 + (f"**{layout} failed a layout check (top bar, notice line or Menu).** " if layout else "Top bar and notice line checks passed. ")
                 + (f"{problems} could not be taken (does not fail the checks)." if problems else ""))
    lines += ["", "| Page | Theme | Size | File | Console errors and layout |", "|---|---|---|---|---|"]
    for r in results:
        lines.append("| " + " | ".join(cell(x) for x in (
            f"`{r.shot.label}`", r.shot.theme, _size(r), r.shot.file if r.image != (0, 0) else "-",
            ("**" + _status(r) + "**") if (r.errors or r.layout) else _status(r))) + " |")
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------------------------------------

def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--only", choices=("tv", "web"), help="take only TV pages or only web pages")
    ap.add_argument("--page", help="take one page, e.g. index or tv.html")
    ap.add_argument("--out", default=str(ROOT / "screens-out"), help="output folder (default screens-out/)")
    ap.add_argument("--chromium", help="path to Chromium or Chrome (default: CHROME_PATH, then the PATH)")
    ap.add_argument("--wait", type=float, default=1.5, help="seconds to let a page draw after it loads")
    ap.add_argument("--no-sandbox", action="store_true", help="start Chromium with --no-sandbox (CI runners)")
    ap.add_argument("--summary", help="append a Markdown table to this file (the checks job summary)")
    args = ap.parse_args(argv)

    out = Path(args.out).resolve()
    out.mkdir(parents=True, exist_ok=True)
    for old in out.glob("*.png"):
        old.unlink()
    pages = {p.name: p.read_text(encoding="utf-8") for p in sorted(WEB.glob("*.html"))}
    if args.page and (args.page if args.page.endswith(".html") else args.page + ".html") not in pages:
        print(f"no page {args.page} in web/ (pages: {', '.join(pages)})", file=sys.stderr)
        return EXIT_PROBLEM
    if not (WEB / "data" / "portfolio.json").exists():
        print("note: web/data/portfolio.json is missing; run python3 build.py first", file=sys.stderr)

    def report(results: list[Result], problem: str = "") -> int:
        print(text_table(results))
        if problem:
            print(problem, file=sys.stderr)
        if args.summary:
            md = markdown(results, "Screenshots")
            if problem:
                md += f"\n**No pictures:** {problem}\n"
            with open(args.summary, "a", encoding="utf-8") as f:
                f.write(md)
        if any(r.errors or r.layout for r in results):
            return EXIT_CONSOLE
        return EXIT_PROBLEM if problem or any(r.problem for r in results) else EXIT_OK

    chromium = find_chromium(args.chromium)
    if not chromium:
        return report([], "no Chromium or Chrome found: install one, or pass --chromium PATH")

    server, base = serve(WEB)
    profile = out / "chromium-profile"
    proc = cdp = None
    try:
        proc, ws = start_browser(chromium, profile, args.no_sandbox)
        cdp = CDP(ws)
        wants_tv = args.only in (None, "tv") and (not args.page or args.page in ("tv", "tv.html"))
        dom_ids = discover_tv_ids(cdp, base, args.wait) if wants_tv else []
        shots = plan(pages, tv_panels(pages.get("tv.html", ""), dom_ids), args.only, args.page)
        results = []
        for shot in shots:
            r = take(cdp, base, shot, out, args.wait)
            results.append(r)
            state = "ERROR" if (r.errors or r.layout) else "no picture" if r.problem else "ok" if r.image != (0, 0) else "skipped"
            print(f"  {shot.file:48} {state}", flush=True)
        if args.only in (None, "web"):
            for shot in layout_plan(pages, args.page):
                r = take_check(cdp, base, shot, args.wait)
                results.append(r)
                state = "ERROR" if r.layout else "no answer" if r.problem else "ok"
                print(f"  {'layout ' + shot.url_path + ' ' + str(shot.width):48} {state}", flush=True)
        print()
        return report(results)
    except (RuntimeError, TimeoutError, OSError) as e:
        return report([], f"screenshots stopped: {e}")
    finally:
        if cdp:
            cdp.close()
        if proc:
            proc.terminate()
            try:
                proc.wait(10)
            except subprocess.TimeoutExpired:
                proc.kill()
        server.shutdown()
        shutil.rmtree(profile, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
