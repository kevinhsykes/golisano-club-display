#!/usr/bin/env python3
"""Open pages in headless Chromium and report what a reader would see go wrong.

    python3 tools/page_check.py                  # every page, in all three data modes
    python3 tools/page_check.py --page holding   # one page
    python3 tools/page_check.py --chromium /path/to/chrome

For each page it reports:
- uncaught errors and console errors (a script that throws leaves a section blank);
- "NaN", "undefined" or "Infinity" in the visible text, in a title or aria-label, or in an SVG
  <title> (a number built from a field the payload does not carry).

The three data modes are the full payload (dollars shown), `?amounts=hide` on the full payload,
and the percent-only payload (`?data=data/portfolio.public.json`, what the cafe TV and the memo QR
code use). tv.html is checked once per panel.

Tests use check() with a changed copy of the payload: fixtures are served from /__fixtures/, so a
test can open `holding.html?s=AAPL&data=__fixtures/x.json`. test/test_page_check.py has examples.

Exit code: 0 nothing found, 1 something found, 2 no browser. Build the payloads first
(`python3 build.py` and `python3 build.py --public --out web/data/portfolio.public.json`).
Standard library only; it reuses the browser driver in tools/screens.py.
"""
from __future__ import annotations

import argparse
import functools
import http.server
import json
import shutil
import sys
import tempfile
import threading
from dataclasses import dataclass, field
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import screens  # noqa: E402

ROOT = screens.ROOT
WEB = screens.WEB
MODES = (("full", ""), ("amounts=hide", "amounts=hide"), ("percent-only", "data=data/portfolio.public.json"))
SKIP_PAGES = {"screens.html"}  # a list of links, no data

# Visible text, titles and aria-labels, SVG <title>s and chart tooltips.
SCAN = r"""(() => {
  const bad = /\bNaN\b|\bundefined\b|\bInfinity\b/;
  const out = [];
  const add = (where, text) => { if (text && bad.test(text)) {
    const m = text.match(bad); const i = Math.max(0, m.index - 50);
    out.push(`${where}: …${text.slice(i, m.index + 40).replace(/\s+/g, ' ').trim()}…`); } };
  add('text', document.body ? document.body.innerText : '');
  for (const n of document.querySelectorAll('[title],[aria-label]')) {
    add('title', n.getAttribute('title')); add('aria-label', n.getAttribute('aria-label'));
  }
  for (const n of document.querySelectorAll('svg title')) add('svg title', n.textContent);
  for (const n of document.querySelectorAll('.ctip')) add('tooltip', n.textContent);
  return [...new Set(out)].slice(0, 12);
})()"""


@dataclass
class Check:
    url: str
    errors: list[str] = field(default_factory=list)
    bad_text: list[str] = field(default_factory=list)
    value: object = None      # what the `probe` expression returned
    tap_values: list = field(default_factory=list)   # `tap_probe` after each tap
    problem: str = ""

    @property
    def ok(self) -> bool:
        return not (self.errors or self.bad_text or self.problem)


class _Handler(screens.QuietHandler):
    fixtures: Path | None = None

    def translate_path(self, path):
        p = path.split("?", 1)[0]
        if p.startswith("/__fixtures/") and self.fixtures:
            return str(self.fixtures / Path(p).name)
        # a test's own copy of a saved history file (Browser.history_fixture) stands in for the real one
        if p.startswith("/data/history/") and self.fixtures and (self.fixtures / "history" / Path(p).name).is_file():
            return str(self.fixtures / "history" / Path(p).name)
        return super().translate_path(path)


class Browser:
    """One headless Chromium, one local server for web/, and a folder of fixture payloads."""

    def __init__(self, chromium: str | None = None, no_sandbox: bool = False):
        path = screens.find_chromium(chromium)
        if not path:
            raise RuntimeError("no Chromium or Chrome found")
        self.tmp = Path(tempfile.mkdtemp(prefix="page-check-", dir=str(ROOT)))
        self.fixtures = self.tmp / "fixtures"
        self.fixtures.mkdir()
        handler = type("H", (_Handler,), {"fixtures": self.fixtures})
        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(handler, directory=str(WEB)))
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.base = f"http://127.0.0.1:{self.server.server_address[1]}/"
        self.proc, ws = screens.start_browser(path, self.tmp / "profile", no_sandbox)
        self.cdp = screens.CDP(ws)

    def fixture(self, name: str, payload: dict) -> str:
        """Save a payload for pages to load; returns the ?data= value."""
        (self.fixtures / name).write_text(json.dumps(payload), encoding="utf-8")
        return f"__fixtures/{name}"

    def history_fixture(self, symbol: str, doc: dict) -> None:
        """Serve `doc` as data/history/<symbol>.json until clear_history_fixtures() (the real file is untouched)."""
        d = self.fixtures / "history"
        d.mkdir(exist_ok=True)
        (d / f"{symbol.replace('/', '-')}.json").write_text(json.dumps(doc), encoding="utf-8")

    def clear_history_fixtures(self) -> None:
        shutil.rmtree(self.fixtures / "history", ignore_errors=True)

    def check(self, url_path: str, *, size=(1440, 900), act: str = "", probe: str = "", wait: float = 1.0,
              settle: float = 0.4, taps: list[str] | None = None, tap_probe: str = "") -> Check:
        """Open url_path, run `act` (a JS expression, may return a promise), then scan the page.
        `probe` is a JS expression whose value comes back in Check.value. `taps`: JS expressions giving
        [x, y] in the window; each is tapped with a touch (touch emulation on), then `tap_probe` runs and
        its value is added to Check.tap_values."""
        res = Check(url_path)
        shot = screens.Shot("", url_path.split("?")[0], "?" + url_path.split("?", 1)[1] if "?" in url_path else "",
                            size[0], size[1], "light", False)
        ctx = session = None
        cdp = self.cdp
        try:
            ctx, session = screens.open_page(cdp, self.base, shot, wait)
            if act:
                cdp.send("Runtime.evaluate", {"expression": act, "awaitPromise": True}, session)
                cdp.drain(settle)
            if taps:
                cdp.send("Emulation.setTouchEmulationEnabled", {"enabled": True, "maxTouchPoints": 5}, session)
                for where in taps:
                    r = cdp.send("Runtime.evaluate", {"expression": where, "returnByValue": True}, session)
                    x, y = r["result"]["value"]
                    pts = [{"x": x, "y": y, "radiusX": 2, "radiusY": 2, "force": 1, "id": 1}]
                    cdp.send("Input.dispatchTouchEvent", {"type": "touchStart", "touchPoints": pts}, session)
                    cdp.send("Input.dispatchTouchEvent", {"type": "touchEnd", "touchPoints": []}, session)
                    cdp.drain(settle)
                    if tap_probe:
                        r = cdp.send("Runtime.evaluate", {"expression": tap_probe, "returnByValue": True}, session)
                        res.tap_values.append(r.get("result", {}).get("value"))
            r = cdp.send("Runtime.evaluate", {"expression": SCAN, "returnByValue": True}, session)
            res.bad_text = list(r.get("result", {}).get("value") or [])
            if probe:
                r = cdp.send("Runtime.evaluate", {"expression": probe, "returnByValue": True, "awaitPromise": True}, session)
                res.value = r.get("result", {}).get("value")
            cdp.drain(0.1)
        except (RuntimeError, TimeoutError, OSError, KeyError) as e:
            res.problem = str(e)
        finally:
            for ev in [e for e in cdp.events if e.get("sessionId") == session]:
                text, url = screens._console_text(ev)
                if text and (not url or url.startswith(self.base)) and "favicon" not in text:
                    res.errors.append(text[:300])
            cdp.events = [e for e in cdp.events if session is None or e.get("sessionId") != session]
            if ctx:
                try:
                    cdp.send("Target.disposeBrowserContext", {"browserContextId": ctx})
                except (RuntimeError, TimeoutError, OSError):
                    pass
        return res

    def close(self) -> None:
        self.cdp.close()
        self.proc.terminate()
        try:
            self.proc.wait(10)
        except Exception:  # noqa: BLE001
            self.proc.kill()
        self.server.shutdown()
        shutil.rmtree(self.tmp, ignore_errors=True)


def page_urls(page: str | None = None) -> list[str]:
    pages = sorted(p.name for p in WEB.glob("*.html") if p.name not in SKIP_PAGES)
    if page:
        page = page if page.endswith(".html") else page + ".html"
        pages = [p for p in pages if p == page]
    urls = []
    for name in pages:
        extra = {"holding.html": ["s=AAPL", "s=RDDT"]}.get(name, [""])
        panels = screens.tv_panels((WEB / name).read_text(encoding="utf-8")) if name == "tv.html" else [""]
        for _, mode in MODES:
            for e in extra:
                for panel in panels:
                    q = "&".join(x for x in (e, f"panel={panel}" if panel else "", mode) if x)
                    urls.append(f"{name}?{q}" if q else name)
    return urls


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--page", help="one page, e.g. holding or tv.html")
    ap.add_argument("--chromium", help="path to Chromium or Chrome")
    ap.add_argument("--no-sandbox", action="store_true")
    ap.add_argument("--wait", type=float, default=1.0)
    args = ap.parse_args(argv)
    try:
        b = Browser(args.chromium, args.no_sandbox)
    except RuntimeError as e:
        print(e, file=sys.stderr)
        return 2
    found = 0
    try:
        for url in page_urls(args.page):
            size = screens.TV_SIZE if url.split("?")[0] in screens.TV_PAGES else (1440, 900)
            r = b.check(url, size=size, wait=args.wait)
            if r.ok:
                print(f"ok    {url}")
                continue
            found += 1
            print(f"FOUND {url}")
            for x in r.errors + r.bad_text + ([r.problem] if r.problem else []):
                print(f"        {x}")
    finally:
        b.close()
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
