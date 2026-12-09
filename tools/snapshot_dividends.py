"""Build data/source/dividends.json: every dividend with an ex-date on or after the Sept 22
statement, per share, with its pay date and where each field came from.

The club receives no brokerage statements for dividends, so public data is the source of record:

  ex-date and amount per share   Yahoo Finance chart API, `events=div` (the same endpoint
                                 tools/snapshot_quotes.py and snapshot_history.py use)
  pay date and record date       stockanalysis.com's dividend page for the symbol

Both sources are fetched and the ex-date and amount are compared. A disagreement is reported
and the row is kept with the Yahoo values (the endpoint the repo already depends on) and a note.

Shares held on each ex-date are NOT computed here: build.py does that from positions.json, so
the money math lives with the rest of the portfolio math and its tests.

Run:  python3 tools/snapshot_dividends.py
"""
import datetime
import html as html_lib
import json
import re
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "data" / "source"
OUT = SRC / "dividends.json"
STATEMENT_DATE = "2026-09-22"
YAHOO_UA = {"User-Agent": "Mozilla/5.0"}            # Yahoo's chart API refuses a browser-like UA from scripts
WEB_UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120 Safari/537.36"}


def yahoo_dividends(symbol, since):
    """[(ex_date, amount, source_url)] for `symbol`, ex-date on or after `since`."""
    y = symbol.replace("/", "-")
    p1 = int(datetime.datetime.fromisoformat(f"{since}T00:00:00+00:00").timestamp())
    p2 = int(time.time()) + 86400
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{y}?period1={p1}&period2={p2}&interval=1d&events=div"
    res = json.load(urllib.request.urlopen(urllib.request.Request(url, headers=YAHOO_UA), timeout=20))["chart"]["result"][0]
    events = (res.get("events") or {}).get("dividends") or {}
    rows = []
    for ev in events.values():
        day = datetime.datetime.fromtimestamp(ev["date"], datetime.timezone.utc).strftime("%Y-%m-%d")
        if day >= since:
            rows.append((day, float(ev["amount"]), url))
    return sorted(rows)


def stockanalysis_dividends(symbol):
    """{ex_date: (amount, record_date, pay_date)} from the symbol's dividend page, or {} if blocked."""
    y = symbol.replace("/", "-").lower()
    url = f"https://stockanalysis.com/stocks/{y}/dividend/"
    try:
        html = urllib.request.urlopen(urllib.request.Request(url, headers=WEB_UA), timeout=25).read().decode("utf-8", "replace")
    except Exception as e:                                   # a blocked or missing page is not fatal
        print(f"{symbol}: stockanalysis dividend page unavailable ({type(e).__name__}: {e}); pay dates left null", file=sys.stderr)
        return {}
    text = re.sub(r"<(script|style).*?</\1>", "", html, flags=re.S)
    text = re.sub(r"<!--.*?-->", "", text, flags=re.S)
    cells = [c.strip() for c in re.sub(r"[ \t\r]+", " ", html_lib.unescape(re.sub(r"<[^>]+>", "|", text))).split("|")]
    cells = [c for c in cells if c]
    if "Pay Date" not in cells:
        return {}
    start = cells.index("Pay Date") + 1          # the first data row follows the header cell
    out, i = {}, start
    while i + 3 < len(cells):
        m = re.fullmatch(r"([A-Z][a-z]{2} \d{1,2}, \d{4})", cells[i])
        amt = re.fullmatch(r"\$([\d.]+)", cells[i + 1])
        if not (m and amt):
            break
        day = datetime.datetime.strptime(m.group(1), "%b %d, %Y").strftime("%Y-%m-%d")
        rec = cells[i + 2] if re.fullmatch(r"[A-Z][a-z]{2} \d{1,2}, \d{4}", cells[i + 2]) else None
        pay = cells[i + 3] if re.fullmatch(r"[A-Z][a-z]{2} \d{1,2}, \d{4}", cells[i + 3]) else None
        out[day] = (float(amt.group(1)), rec and datetime.datetime.strptime(rec, "%b %d, %Y").strftime("%Y-%m-%d"),
                    pay and datetime.datetime.strptime(pay, "%b %d, %Y").strftime("%Y-%m-%d"))
        i += 4
    return out


def main():
    positions = json.loads((SRC / "positions.json").read_text(encoding="utf-8"))
    symbols = [i["symbol"] for i in positions["instruments"]]
    now = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    rows, disagree = [], []
    for sym in symbols:
        try:
            events = yahoo_dividends(sym, STATEMENT_DATE)
        except Exception as e:
            print(f"{sym}: Yahoo dividend fetch failed ({e}); nothing written for this symbol", file=sys.stderr)
            continue
        if not events:
            time.sleep(1.0)
            continue
        pay = stockanalysis_dividends(sym)
        for ex, amount, url in events:
            got = pay.get(ex)
            note = None
            if got and abs(got[0] - amount) > 0.0005:
                note = f"stockanalysis.com lists ${got[0]:.3f} for this ex-date; Yahoo's ${amount:.3f} is used"
                disagree.append({"symbol": sym, "ex_date": ex, "yahoo": amount, "stockanalysis": got[0]})
            rows.append({
                "symbol": sym, "ex_date": ex, "amount_per_share": f"{amount:.4f}".rstrip("0").rstrip("."),
                "record_date": got[1] if got else None, "pay_date": got[2] if got else None,
                "source": "Yahoo Finance chart API, events=div",
                "source_url": url,
                "pay_date_source": "stockanalysis.com dividend page" if got and got[2] else None,
                "pay_date_source_url": f"https://stockanalysis.com/stocks/{sym.replace('/', '-').lower()}/dividend/" if got else None,
                "retrieved_at_utc": now, "note": note,
            })
        time.sleep(1.0)
    doc = {
        "schema": "club-dividends.v1",
        "since": STATEMENT_DATE,
        "retrieved_at_utc": now,
        "method": ("Ex-date and amount per share from the Yahoo Finance chart API (events=div); pay and record dates "
                   "from the symbol's stockanalysis.com dividend page. Shares held on each ex-date are computed by "
                   "build.py from positions.json. Public data is the source of record: the club holds no dividend "
                   "statements."),
        "rows": sorted(rows, key=lambda r: (r["ex_date"], r["symbol"])),
        "disagreements": disagree,
    }
    OUT.write_text(json.dumps(doc, indent=1), encoding="utf-8")
    print(f"wrote {len(rows)} dividend rows for {len({r['symbol'] for r in rows})} symbols to {OUT}"
          + (f"; {len(disagree)} amount disagreements" if disagree else ""))


if __name__ == "__main__":
    main()
