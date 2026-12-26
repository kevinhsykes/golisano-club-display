#!/usr/bin/env python3
"""Upcoming earnings and declared ex-dividend dates for the symbols held now -> data/source/calendar-events.json.

Issue #42. Public sources only, and every event records the address it came from (`source_url`):
  - Earnings date: the Yahoo Finance quote page (finance.yahoo.com/quote/<SYM>/). The page carries
    Yahoo's own quoteSummary data, `calendarEvents.earnings`: `earningsDate` and
    `isEarningsDateEstimate`. `confirmed` is true only when Yahoo says the date is not an estimate,
    which means the company announced it. When Yahoo has no date, Nasdaq's earnings-date API
    (api.nasdaq.com/api/analyst/<SYM>/earnings-date, data from Zacks) is the fallback, always
    `confirmed: false`: its text does not say clearly when a company confirmed a date.
    `time` ("before open", "after close", "during market hours") is filled only for a confirmed
    Yahoo date. An estimated date's time is a placeholder, so it stays null.
  - Declared ex-dividend dates: Nasdaq's dividend calendar (api.nasdaq.com/api/calendar/dividends?date=...),
    one request per NYSE session in the next HORIZON_DAYS. A row there is a declared dividend: it has the
    amount per share, pay, record and announcement dates. A future `exDividendDate` on the Yahoo page
    with no Nasdaq row is added without an amount (Yahoo gives only the date).
Funds (SPY) get no earnings date. Only dates today (New York) or later are kept.

Never fails the build:
  - one symbol's Yahoo page and Nasdaq fallback both fail -> that symbol keeps its previous earnings
    events (still today or later), with a WARNING line;
  - one day of Nasdaq's dividend calendar fails -> previous ex-dividend events on that day are kept,
    with a WARNING line;
  - no source has an earnings date for a symbol -> a WARNING line, and a previous date still ahead is kept.
Kept events keep their old `retrieved_at_utc`, so the file shows how old they are.
build.py adds the events in the next 60 days to both payloads (dates and per-share amounts are public).
These are only dates: build.py counts a dividend as earned from data/source/dividends.json alone, after
its ex-date.

Run:  python3 tools/snapshot_calendar.py                      (every symbol held now)
      python3 tools/snapshot_calendar.py --max-age-hours 20   (skip when the file is newer than that;
                                                               the scheduled pages workflow uses this)
"""
import datetime
import html
import json
import re
import sys
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
from holdings import current_symbols  # noqa: E402

SRC = ROOT / "data" / "source"
OUT = SRC / "calendar-events.json"
SCHEMA = "calendar-events.v1"
ET = ZoneInfo("America/New_York")
HORIZON_DAYS = 90        # days of Nasdaq's dividend calendar to read; build.py shows the next 60
PAUSE = 0.3              # seconds between requests
DAY_WORKERS = 4          # Nasdaq dividend-calendar days fetched at once
UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/120 Safari/537.36",
      "Accept": "application/json, text/html"}

YAHOO_PAGE = "https://finance.yahoo.com/quote/{y}/"
NASDAQ_EARNINGS = "https://api.nasdaq.com/api/analyst/{n}/earnings-date"
NASDAQ_DIVIDENDS = "https://api.nasdaq.com/api/calendar/dividends?date={d}"


def log(msg):
    print(msg, file=sys.stderr)


def warn(msg):
    log(f"WARNING {msg}")


def fetch_text(url):
    """The body of `url` as text. Tests replace this function; nothing else touches the network."""
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=5) as r:
        return r.read().decode("utf-8", "replace")


def yahoo_symbol(sym):
    return sym.replace("/", "-")


def nasdaq_symbol(sym):
    return sym.replace("/", ".")


def same_symbol(a, b):
    """BRK/B, BRK.B and BRK-B are one symbol."""
    norm = lambda s: re.sub(r"[./-]", "/", str(s or "").strip().upper())
    return norm(a) == norm(b)


def amount_str(x):
    """A per-share amount as the source gave it, without float noise: 0.340625 -> "0.340625", 1.5 -> "1.5"."""
    return f"{float(x):.6f}".rstrip("0").rstrip(".")


def us_date(s):
    """"12/15/2026" -> "2026-12-15"; None for blank or "N/A"."""
    s = str(s or "").strip()
    if not s or s.upper() == "N/A":
        return None
    return datetime.datetime.strptime(s, "%m/%d/%Y").date().isoformat()


# ---------- Yahoo quote page ----------
SCRIPT = re.compile(r'<script type="application/json" data-sveltekit-fetched data-url="([^"]*)"[^>]*>(.*?)</script>', re.S)


def yahoo_calendar(page):
    """`calendarEvents` from the quoteSummary data inside a Yahoo quote page; {} when the page has none
    (a fund). Raises ValueError when the page has no quoteSummary data at all (a changed or blocked page)."""
    found = False
    for m in SCRIPT.finditer(page):
        if "quoteSummary" not in html.unescape(m.group(1)):
            continue
        outer = json.loads(m.group(2))
        body = json.loads(outer["body"]) if isinstance(outer.get("body"), str) else outer.get("body") or {}
        for r in (body.get("quoteSummary") or {}).get("result") or []:
            found = True
            if r.get("calendarEvents"):
                return r["calendarEvents"]
    if not found:
        raise ValueError("no quoteSummary data in the page")
    return {}


def call_time(raw, ymd):
    """When in the day a confirmed report comes, from Yahoo's timestamp; None when it gives no time."""
    t = datetime.datetime.fromtimestamp(raw, datetime.timezone.utc).astimezone(ET)
    if t.date().isoformat() != ymd or (t.hour, t.minute) == (0, 0):
        return None
    if (t.hour, t.minute) < (9, 30):
        return "before open"
    if t.hour >= 16:
        return "after close"
    return "during market hours"


def yahoo_earnings(cal, sym, url, now, today):
    """The next earnings event from Yahoo's calendarEvents, or None."""
    e = cal.get("earnings") or {}
    dates = sorted((d for d in e.get("earningsDate") or [] if d.get("fmt") and d["fmt"] >= today), key=lambda d: d["fmt"])
    if not dates:
        return None
    confirmed = e.get("isEarningsDateEstimate") is False
    ev = {"symbol": sym, "type": "earnings", "date": dates[0]["fmt"],
          "time": call_time(dates[0]["raw"], dates[0]["fmt"]) if confirmed and dates[0].get("raw") else None,
          "confirmed": confirmed}
    if len(dates) > 1 and not confirmed:
        ev["date_end"] = dates[-1]["fmt"]     # Yahoo's estimate is a window: earliest and latest day
    ev.update({"source": "Yahoo Finance quote page, calendarEvents.earnings "
                         + ("(not an estimate: the company announced it)" if confirmed else "(isEarningsDateEstimate: true)"),
               "source_url": url, "retrieved_at_utc": now})
    return ev


def yahoo_ex_dividend(cal, sym, url, now, today):
    """A future ex-dividend date Yahoo shows (no amount: Yahoo gives only the date), or None."""
    x = cal.get("exDividendDate") or {}
    if not x.get("fmt") or x["fmt"] < today:
        return None
    pay = (cal.get("dividendDate") or {}).get("fmt")
    return {"symbol": sym, "type": "ex_dividend", "date": x["fmt"], "amount": None,
            "pay_date": pay if pay and pay >= x["fmt"] else None, "record_date": None, "declared_date": None,
            "source": "Yahoo Finance quote page, calendarEvents.exDividendDate (amount not given)",
            "source_url": url, "retrieved_at_utc": now}


# ---------- Nasdaq ----------
NASDAQ_ON = re.compile(r"report earnings on\s+(\d{2}/\d{2}/\d{4})(?:\s+(before market open|after market close))?", re.I)


def nasdaq_earnings(doc, sym, url, now, today):
    """The next earnings event from Nasdaq's earnings-date API (Zacks), always unconfirmed; None when it has no date."""
    text = re.sub(r"\s+", " ", str(((doc or {}).get("data") or {}).get("reportText") or ""))
    m = NASDAQ_ON.search(text)
    if not m:
        return None
    date = us_date(m.group(1))
    if date < today:
        return None
    when = {"before market open": "before open", "after market close": "after close"}.get((m.group(2) or "").lower())
    return {"symbol": sym, "type": "earnings", "date": date, "time": when, "confirmed": False,
            "source": "Nasdaq earnings date (Zacks Investment Research): " + text[:200].strip(),
            "source_url": url, "retrieved_at_utc": now}


def nasdaq_dividend_rows(doc):
    return (((doc or {}).get("data") or {}).get("calendar") or {}).get("rows") or []


def nasdaq_ex_dividends(rows, symbols, url, now):
    """Declared ex-dividend events for `symbols` from one day of Nasdaq's dividend calendar."""
    out = []
    for r in rows:
        sym = next((s for s in symbols if same_symbol(s, r.get("symbol"))), None)
        ex = us_date(r.get("dividend_Ex_Date"))
        if not sym or not ex or r.get("dividend_Rate") in (None, "", "N/A"):
            continue
        out.append({"symbol": sym, "type": "ex_dividend", "date": ex, "amount": amount_str(r["dividend_Rate"]),
                    "pay_date": us_date(r.get("payment_Date")), "record_date": us_date(r.get("record_Date")),
                    "declared_date": us_date(r.get("announcement_Date")),
                    "source": "Nasdaq dividend calendar (declared dividend: amount, record, pay and announcement dates)",
                    "source_url": url, "retrieved_at_utc": now})
    return out


def sessions(today, days, holidays):
    """NYSE sessions from `today` through `today + days` (weekdays that are not holidays)."""
    d0 = datetime.date.fromisoformat(today)
    out = []
    for i in range(days + 1):
        d = d0 + datetime.timedelta(days=i)
        if d.weekday() < 5 and d.isoformat() not in holidays:
            out.append(d.isoformat())
    return out


# ---------- the snapshot ----------
def collect(symbols, funds, previous, now, today, holidays, pause=PAUSE):
    """The new file's events. `previous` is the last file's events (kept on a failed fetch)."""
    prev = [e for e in previous if e.get("date", "") >= today and e.get("symbol") in symbols]
    events = []
    # The workflow stops the whole command at 300 s. Finish Yahoo before calling Nasdaq,
    # and let skipped requests use the same saved rows as any other failed fetch.
    start = time.monotonic()
    def fetch(url, limit):
        if time.monotonic() - start >= limit:
            raise TimeoutError("calendar fetch budget exhausted")
        return fetch_text(url)

    yahoo = {}
    for sym in symbols:
        url = YAHOO_PAGE.format(y=yahoo_symbol(sym))
        try:
            yahoo[sym] = (yahoo_calendar(fetch(url, 110)), url)
        except Exception as e:
            warn(f"{sym}: Yahoo quote page failed ({type(e).__name__}: {e})")
        time.sleep(pause)

    for sym in symbols:
        if sym in funds:
            continue
        ev = yahoo_earnings(yahoo[sym][0], sym, yahoo[sym][1], now, today) if sym in yahoo else None
        nasdaq_failed = False
        if not ev:
            nurl = NASDAQ_EARNINGS.format(n=nasdaq_symbol(sym))
            try:
                ev = nasdaq_earnings(json.loads(fetch(nurl, 160)), sym, nurl, now, today)
            except Exception as e:
                nasdaq_failed = True
                warn(f"{sym}: Nasdaq earnings date failed ({type(e).__name__}: {e})")
            time.sleep(pause)
        if ev:
            events.append(ev)
            continue
        kept = [e for e in prev if e["symbol"] == sym and e["type"] == "earnings"]
        if sym not in yahoo and nasdaq_failed:
            warn(f"{sym}: earnings date fetch failed; kept {len(kept)} previous event(s)")
        else:
            warn(f"{sym}: no source has an upcoming earnings date; kept {len(kept)} previous event(s)")
        events += kept

    def one_day(day):
        url = NASDAQ_DIVIDENDS.format(d=day)
        try:
            return day, nasdaq_ex_dividends(nasdaq_dividend_rows(json.loads(fetch(url, 235))), symbols, url, now), None
        except Exception as e:
            return day, [], e
        finally:
            time.sleep(pause)

    divs, failed_days = {}, []
    # About 60 sessions at 1-2 seconds each: DAY_WORKERS requests at a time keeps the run near a minute.
    with ThreadPoolExecutor(max_workers=DAY_WORKERS) as pool:
        for day, found, err in pool.map(one_day, sessions(today, HORIZON_DAYS, holidays)):
            if err is not None:
                failed_days.append(day)
                warn(f"Nasdaq dividend calendar {day} failed ({type(err).__name__}: {err})")
            for ev in found:
                divs.setdefault((ev["symbol"], ev["date"]), ev)
    for e in prev:
        if e["type"] == "ex_dividend" and e["date"] in failed_days:
            divs.setdefault((e["symbol"], e["date"]), e)
            warn(f"{e['symbol']}: kept previous ex-dividend {e['date']} (that day's calendar failed)")
    for sym, (cal, url) in yahoo.items():
        ev = yahoo_ex_dividend(cal, sym, url, now, today)
        if ev and (sym, ev["date"]) not in divs:
            divs[(sym, ev["date"])] = ev
    for sym in symbols:
        if sym not in yahoo:
            for e in prev:
                if e["symbol"] == sym and e["type"] == "ex_dividend" and (sym, e["date"]) not in divs and "yahoo" in e["source_url"]:
                    divs[(sym, e["date"])] = e    # Yahoo page failed: keep the date it gave last time
    events += divs.values()
    return sorted(events, key=lambda e: (e["date"], e["symbol"], e["type"]))


def fresh(path, max_age_hours, now):
    """True when the file at `path` was collected less than `max_age_hours` ago."""
    try:
        got = json.loads(path.read_text(encoding="utf-8"))["collected_at_utc"]
        age = now - datetime.datetime.fromisoformat(got.replace("Z", "+00:00"))
        return age < datetime.timedelta(hours=max_age_hours)
    except (OSError, ValueError, KeyError):
        return False


def main(argv):
    now_dt = datetime.datetime.now(datetime.timezone.utc)
    if "--max-age-hours" in argv:
        hours = float(argv[argv.index("--max-age-hours") + 1])
        if fresh(OUT, hours, now_dt):
            print(f"{OUT.name} is less than {hours:g} hours old; not fetched again")
            return 0
    now = now_dt.strftime("%Y-%m-%dT%H:%M:%SZ")
    today = now_dt.astimezone(ET).date().isoformat()
    positions = json.loads((SRC / "positions.json").read_text(encoding="utf-8"))
    profiles = {p["symbol"]: p for p in json.loads((SRC / "instrument-profiles.json").read_text(encoding="utf-8"))["instruments"]}
    holidays = set(json.loads((SRC / "xnys-calendar.json").read_text(encoding="utf-8"))["weekday_holidays"])
    symbols = current_symbols(positions)
    funds = {s for s in symbols if profiles.get(s, {}).get("type") == "etf"}
    try:
        previous = json.loads(OUT.read_text(encoding="utf-8")).get("events") or []
    except (OSError, ValueError):
        previous = []
    events = collect(symbols, funds, previous, now, today, holidays)
    if not any(e.get("retrieved_at_utc") == now for e in events):
        warn("No fresh calendar events. Keeping the previous file and its collection time.")
        return 1
    doc = {"schema": SCHEMA, "collected_at_utc": now,
           "note": "Upcoming earnings and declared ex-dividend dates for the symbols held now (tools/snapshot_calendar.py). "
                   "An earnings date is confirmed only when the company announced it; others are estimates. "
                   "Dates only: dividends the club earned come from data/source/dividends.json after the ex-date.",
           "symbols": symbols, "events": events}
    OUT.write_text(json.dumps(doc, indent=1) + "\n", encoding="utf-8")
    n = {t: sum(e["type"] == t for e in events) for t in ("earnings", "ex_dividend")}
    print(f"wrote {n['earnings']} earnings and {n['ex_dividend']} ex-dividend events for {len(symbols)} symbols to {OUT}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
