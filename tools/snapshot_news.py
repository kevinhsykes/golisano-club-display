#!/usr/bin/env python3
"""Recent headlines for the companies the club holds -> web/data/news.json.

Source: Yahoo Finance per-ticker RSS (feeds.finance.yahoo.com/rss/2.0/headline?s=<TICKER>).
Yahoo's Terms of Service, section 2(o) "RSS Feeds" (https://legal.yahoo.com/us/en/yahoo/terms/otos/index.html),
allow showing the feed's content "without modification", with attribution to Yahoo and a link to
the full article, and with no advertising. So this file keeps each title exactly as the feed gave
it (no rewriting, no summary; descriptions become plain-text teasers), keeps each item's own article link, and the
page that shows it credits "Headlines via Yahoo Finance". Never add ads next to these items.

Yahoo may stop the feeds at any time. Every failure is quiet: a symbol whose fetch fails keeps its
previous items (until they age out) and is listed in `symbols_failed`; if every symbol fails the
previous file is kept untouched and the exit code is non-zero (the workflow ignores it).

An item is kept when its title names the ticker or the company, is no older than KEEP_DAYS, and
is not a duplicate (same link, or same title, within the file). Funds (SPY) are skipped.
"""
import datetime
import html
import email.utils
import json
from html.parser import HTMLParser
import re
import signal
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
from holdings import current_symbols  # noqa: E402

OUT = ROOT / "web" / "data" / "news.json"
FEED = "https://feeds.finance.yahoo.com/rss/2.0/headline?s={s}&region=US&lang=en-US"
# Says who is asking, with no personal account or site address, so it stays true after the repository moves.
UA = "GolisanoInvestmentClubDisplay/1.0 (student investment club display; headlines for club holdings)"
SOURCE = "Yahoo Finance"
KEEP_DAYS = 7
PAUSE = 1.0             # seconds between requests
SKIP = {"SPY"}          # funds
SCHEMA = "company-news.v1"

# Names a headline may use for a holding, besides what instruments carry. Matched as whole words.
ALIASES = {"GOOGL": ["Alphabet", "Google"], "META": ["Meta", "Facebook"], "BRK/B": ["Berkshire"], "AMD": ["AMD"],
           "UPS": ["United Parcel Service"], "SOFI": ["SoFi"], "NVDA": ["Nvidia"], "MU": ["Micron"], "MKSI": ["MKS Inc", "MKS Instruments"]}
# Other organisations that share a holding's name, and generic market-research press releases.
NOT_THE_COMPANY = {"AAPL": ["Apple Hospitality"], "AMZN": ["Amazon rainforest", "Amazon River", "Amazon basin"],
                   "BRK/B": ["Berkshire Hills", "Berkshire Grey", "Berkshire Bank"], "META": ["Meta Materials", "Meta Financial", "Meta Critical Minerals"]}
# Market-research press releases ("Global Parcel Delivery Market Report 2026"), not news that uses
# "market share" or "market outlook" in passing.
# Market-research press releases. In the feeds they open with "Global ..." and name a market study
# ("Global Logistics Market Report 2026-2030 | ..."), or say "Market Report". Real news, even in
# Title Case ("Stock Market Outlook 2026: What To Expect From Apple", "UPS Global Market Forecast Cut",
# "Nvidia Says AI Chip Market Size Could Hit $1 Trillion"), does not open that way. Case-sensitive.
_NOISE = re.compile(r"^Global\b.*\bMarket (Report|Size|Share|Research|Analysis|Forecast|Outlook|Trends?|Growth|Insights)\b"
                    r"|\bMarket Report\b")
RUN_BUDGET = 240        # seconds for the whole fetch; later symbols keep their previous items
_SUFFIX = re.compile(r"\s+(class\s+[a-z]|inc\.?|corp\.?|corporation|co\.?|ltd\.?)$", re.I)


def tickers(symbol):
    """Forms a headline may print for the ticker: BRK/B -> BRK.B, BRK-B, BRK/B."""
    return {symbol, symbol.replace("/", "."), symbol.replace("/", "-")}


def company_names(symbol, name):
    """Company names to look for, class suffix removed ("Meta Platforms Class A" -> "Meta Platforms")."""
    base = name or ""
    while _SUFFIX.search(base):
        base = _SUFFIX.sub("", base)
    out = [n for n in [base, *ALIASES.get(symbol, [])] if n]
    return list(dict.fromkeys(out))


def mentions(title, symbol, name):
    """True when the title names the ticker or the company: exact case, whole words (so "meta-analysis" is
    not Meta), not another organisation with the same name, and not a market-research press release."""
    if _NOISE.search(title) or any(x.casefold() in title.casefold() for x in NOT_THE_COMPANY.get(symbol, [])):
        return False
    for t in tickers(symbol):
        if re.search(r"(?<![A-Za-z0-9.\-/])" + re.escape(t) + r"(?![A-Za-z0-9\-/]|\.[A-Za-z0-9])", title):
            return True
    for n in company_names(symbol, name):
        if re.search(r"(?<![A-Za-z0-9])" + re.escape(n) + r"(?![A-Za-z0-9])", title):
            return True
    return False


def parse_date(text):
    try:
        d = email.utils.parsedate_to_datetime((text or "").strip())
    except (TypeError, ValueError):
        return None
    if d is None:
        return None
    if d.tzinfo is None:
        d = d.replace(tzinfo=datetime.timezone.utc)
    return d.astimezone(datetime.timezone.utc)


def iso(d):
    return d.strftime("%Y-%m-%dT%H:%M:%SZ")


_BLOCK = {"p", "div", "br", "li", "ul", "ol", "h1", "h2", "h3", "h4", "h5", "h6", "blockquote", "tr"}
# A description counts as HTML when it has a closing tag or a block-level/line-break tag (<p>, <div>,
# <li>, <br>, <img> ..., with or without attributes, closed or not). Plain text that happens to contain
# "<strong>" or "x < 5" is kept exactly as written.
_HTML = re.compile(r"</[A-Za-z][A-Za-z0-9]*\s*>|<(p|div|br|li|ul|ol|h[1-6]|blockquote|tr|img)\b[^<>]*>", re.I)


class _TextContent(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts, self.skip = [], 0

    def _newline(self):
        if self.parts and not self.parts[-1].endswith("\n"):
            self.parts.append("\n")

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style"):
            self.skip += 1
        elif tag in _BLOCK:
            self._newline()

    def handle_endtag(self, tag):
        if tag in ("script", "style"):
            self.skip = max(0, self.skip - 1)
        elif tag in _BLOCK:
            self._newline()

    def handle_data(self, data):
        if not self.skip:
            self.parts.append(data)


def plain_teaser(description):
    """The feed's teaser as plain text, words unchanged. Plain descriptions only have entities decoded.
    HTML descriptions keep their text, with a line break where a paragraph, list item or <br> ends."""
    if not _HTML.search(description):
        return html.unescape(description)
    parser = _TextContent()
    parser.feed(description)
    parser.close()
    return "".join(parser.parts).strip("\n")


def parse_feed(xml_bytes, symbol, name, now):
    """Items of one feed that pass the filters. The title is the feed's own text, only stripped of outer whitespace."""
    root = ET.fromstring(xml_bytes)
    cutoff = now - datetime.timedelta(days=KEEP_DAYS)
    out = []
    for it in root.iter("item"):
        title = (it.findtext("title") or "").strip()
        link = (it.findtext("link") or "").strip()
        when = parse_date(it.findtext("pubDate"))
        if not title or not when or urllib.parse.urlparse(link).scheme != "https":
            continue                      # incomplete rows are dropped; nothing is filled in
        if when < cutoff or when > now + datetime.timedelta(hours=1):
            continue
        if not mentions(title, symbol, name):
            continue
        row = {"symbol": symbol, "title": title, "link": link, "published_utc": iso(when)}
        description = it.find("description")
        # itertext also handles literal XML child markup, besides RSS's usual escaped HTML.
        teaser = plain_teaser("".join(description.itertext())) if description is not None else ""
        if teaser.strip():
            row["teaser"] = teaser
        pub = (it.findtext("source") or "").strip()
        if pub:
            row["publisher"] = pub
        out.append(row)
    return out


def dedupe(rows):
    """Newest first; one row per link and per identical title (the first, newest, wins)."""
    seen_link, seen_title, out = set(), set(), []
    for r in sorted(rows, key=lambda x: (x["published_utc"], x["link"]), reverse=True):
        key_t = re.sub(r"\s+", " ", r["title"]).casefold()
        if r["link"] in seen_link or key_t in seen_title:
            continue
        seen_link.add(r["link"])
        seen_title.add(key_t)
        out.append(r)
    return out


def merge(previous, fresh, failed, now):
    """Fresh items, plus the previous items of symbols that failed (while still inside the age window)."""
    cutoff = iso(now - datetime.timedelta(days=KEEP_DAYS))
    kept = [i for i in previous if i.get("symbol") in failed and str(i.get("published_utc", "")) >= cutoff]
    return dedupe(fresh + kept)


REQUEST_DEADLINE = 30   # seconds per feed, for the whole response (the socket timeout only covers silence)
MAX_BYTES = 2_000_000


def _alarm_available():
    """A SIGALRM timer works only in the main thread on Unix (not on Windows, not in a worker thread)."""
    return threading.current_thread() is threading.main_thread() and hasattr(signal, "setitimer")


class _Deadline:
    """A real-time alarm that interrupts any blocking read (body, chunk framing, headers, TLS) once the
    deadline passes. Only possible where `_alarm_available()`; elsewhere `get` uses a worker thread."""

    def __init__(self, seconds):
        self.seconds = seconds
        self.armed = _alarm_available()

    def _fire(self, signum, frame):
        raise TimeoutError(f"feed took longer than {self.seconds} s")

    def __enter__(self):
        if self.armed:
            self.previous = signal.signal(signal.SIGALRM, self._fire)
            signal.setitimer(signal.ITIMER_REAL, self.seconds)
        return self

    def __exit__(self, *exc):
        if self.armed:
            signal.setitimer(signal.ITIMER_REAL, 0)
            signal.signal(signal.SIGALRM, self.previous)
        return False


def get(url, deadline=REQUEST_DEADLINE):
    """Read one feed, giving up after `deadline` seconds in total even if the server keeps trickling bytes."""
    try:
        if _alarm_available():
            with _Deadline(deadline):
                return _get(url, deadline)
        return _get_in_thread(url, deadline)
    except urllib.error.URLError as e:   # urllib wraps a deadline that passes while it connects
        raise e.reason if isinstance(e.reason, TimeoutError) else e


def _get_in_thread(url, deadline):
    """Without an alarm (Windows, or not the main thread) the read1 loop cannot stop a server that trickles
    the headers or a chunk-size line: http.client waits inside readline. So read in a daemon thread and stop
    waiting at the deadline. The abandoned thread ends when its socket times out or closes."""
    box = {}

    def run():
        try:
            box["data"] = _get(url, deadline)
        except BaseException as e:  # handed to the caller below
            box["error"] = e

    worker = threading.Thread(target=run, daemon=True)
    worker.start()
    worker.join(deadline)
    if worker.is_alive():
        raise TimeoutError(f"feed took longer than {deadline} s")
    if "error" in box:
        raise box["error"]
    return box["data"]


def _get(url, deadline):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/rss+xml, application/xml"})
    end = time.monotonic() + deadline
    chunks, size = [], 0
    with urllib.request.urlopen(req, timeout=10) as resp:
        while True:
            if time.monotonic() > end:
                raise TimeoutError(f"feed took longer than {deadline} s")
            # read1 returns whatever has arrived (read(n) would wait for n bytes), so a server that
            # trickles bytes cannot keep us inside one call past the deadline.
            chunk = resp.read1(16384)
            if not chunk:
                break
            size += len(chunk)
            if size > MAX_BYTES:
                raise ValueError("feed larger than expected")
            chunks.append(chunk)
    return b"".join(chunks)


def main(fetch=get, pause=PAUSE):
    positions = json.loads((ROOT / "data" / "source" / "positions.json").read_text(encoding="utf-8"))
    names = {i["symbol"]: i.get("name") for i in positions.get("instruments", [])}
    symbols = [s for s in current_symbols(positions) if s not in SKIP]
    now = datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0)
    try:
        previous = json.loads(OUT.read_text(encoding="utf-8")).get("items", [])
    except (OSError, ValueError):
        previous = []
    fresh, failed, empty = [], [], []
    started = time.monotonic()
    for n, s in enumerate(symbols):
        if time.monotonic() - started > RUN_BUDGET:
            print(f"{s}: skipped, time budget used")
            failed.append(s)
            continue
        if n:
            time.sleep(pause)
        try:
            root_items = fetch(FEED.format(s=urllib.parse.quote(s.replace("/", "-"))))
            if not ET.fromstring(root_items).findall(".//item"):
                empty.append(s)      # no news (or a blank feed): keep the previous items rather than none
                continue
            fresh += parse_feed(root_items, s, names.get(s), now)
        except Exception as e:
            print(f"{s}: {type(e).__name__}: {e}")
            failed.append(s)
    if len(failed) + len(empty) == len(symbols):
        sys.exit("no feed returned items; previous file kept")
    doc = {"schema": SCHEMA, "source": SOURCE, "checked_at_utc": iso(now),
           "symbols_checked": [s for s in symbols if s not in failed], "symbols_failed": failed,
           "symbols_empty": empty,
           "items": merge(previous, fresh, set(failed) | set(empty), now)}
    tmp = OUT.with_suffix(".tmp")
    tmp.write_text(json.dumps(doc, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    tmp.replace(OUT)
    print(f"{len(doc['items'])} headlines from {len(doc['symbols_checked'])} holdings; failed: {failed or 'none'}")


if __name__ == "__main__":
    main()
