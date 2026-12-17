"""Render the Open Graph share images in web/og/ from web/og/card.html with headless Chromium.

The cards carry a page name and a one-line description, never portfolio numbers, so they stay true and
only need re-rendering when a page is added or renamed. Run:  python3 tools/og_images.py [--chromium PATH]
Snap Chromium cannot read or write outside the home folder, so web/ is served on a local port and
images are rendered in the home folder and copied in.
"""
import functools
import http.server
import shutil
import threading
import subprocess
import sys
import tempfile
import urllib.parse
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OG = ROOT / "web" / "og"
CARDS = {
    "index": ("Our portfolio", "Holdings, return against the S&P 500, trades and dividends, every number explained."),
    "holding": ("One holding, in full", "Price with our trades, lots, analyst targets, beta and dividends."),
    "performance": ("What moved our return", "Each holding's contribution, the benchmarks, and what every trade did."),
    "day": ("A day in the portfolio", "Any trading day since Sept 22: the club, the S&P 500 and every holding."),
    "allocation": ("Where the money is", "Weights, industries, sector coverage against the S&P 500 and look-through."),
    "risk": ("How bumpy is the ride", "Beta, drawdown, volatility, correlation and the market's share of every move."),
    "outlook": ("What analysts and beta expect", "Targets against CAPM, a scorecard, and a range of outcomes with its method."),
    "trades": ("Every trade we made", "Each trade day with its memo, realized results and what happened after."),
    "dividends": ("Income from our holdings", "Every dividend since Sept 22 from public records."),
    "calendar": ("What is coming up", "Earnings, ex-dividend and pay dates, trade days and market holidays."),
    "report": ("Monthly report", "One printable page per month."),
    "methods": ("How every number is made", "Methods and sources for the whole site."),
}


def main():
    a = sys.argv[1:]
    chromium = a[a.index("--chromium") + 1] if "--chromium" in a else shutil.which("chromium") or "/snap/bin/chromium"
    work = Path(tempfile.mkdtemp(prefix="og-", dir=Path.home()))
    # Serve web/ locally: snap Chromium cannot read files outside the home folder.
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(ROOT / "web")))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_address[1]}/og/card.html"
    try:
        for name, (title, sub) in CARDS.items():
            url = base + "?" + urllib.parse.urlencode({"t": title, "s": sub})
            out = work / f"{name}.png"
            subprocess.run([chromium, "--headless", "--disable-gpu", "--hide-scrollbars", "--window-size=1200,630",
                            "--virtual-time-budget=3000", f"--user-data-dir={work / 'profile'}", f"--screenshot={out}", url],
                           check=True, capture_output=True, timeout=60)
            shutil.copy(out, OG / f"{name}.png")
            print(f"wrote web/og/{name}.png")
    finally:
        srv.shutdown()
        shutil.rmtree(work, ignore_errors=True)


if __name__ == "__main__":
    main()
