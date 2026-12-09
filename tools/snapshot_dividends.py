"""Save the dividend history the club never receives statements for.

The club gets no dividend records, so public data is the source of record. This writes
data/source/dividends.json: for every symbol the club holds or has held, each ex-dividend
date, the amount per share, and the pay date, as published by Stock Analysis (which carries
S&P Global's dividend data). build.py multiplies the shares held on each ex-date by the
amount to get the club's dividend rows.

Run:  python3 tools/snapshot_dividends.py
"""
import datetime
import json
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "data" / "source"
OUT = SRC / "dividends.json"
UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120 Safari/537.36"}
SOURCE = ("Stock Analysis dividend history (stockanalysis.com), which carries S&P Global's dividend data; "
          "ex-dividend date, amount per share and pay date as published")


def get(url, tries=3):
    last = None
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers=UA)
            with urllib.request.urlopen(req, timeout=20) as r:
                return json.load(r)
        except Exception as e:  # a rate limit or a transient 5xx: wait and try again
            last = e
            time.sleep(1.5 * (i + 1))
    raise last


def one(symbol, kind):
    """(events, note) for one symbol. kind is 's' (stock) or 'e' (ETF)."""
    try:
        doc = get(f"https://stockanalysis.com/api/symbol/{kind}/{symbol.lower().replace('/', '-')}/dividend")
    except urllib.error.HTTPError as e:
        if e.code == 404:  # the page does not exist: this symbol pays no dividend
            return [], "no dividend history published"
        raise
    if doc.get("status") != 200:
        return [], "no dividend history published"
    data = doc["data"]
    events = []
    for row in data.get("history") or []:
        amt = str(row.get("amt") or "").replace("$", "").replace(",", "").strip()
        if not row.get("dt") or not amt:
            continue
        try:
            float(amt)
        except ValueError:
            continue
        events.append({"ex_date": row["dt"], "pay_date": row.get("pay") or None, "amount": amt})
    events.sort(key=lambda e: e["ex_date"])
    return events, None


def main():
    positions = json.loads((SRC / "positions.json").read_text(encoding="utf-8"))
    symbols = [i["symbol"] for i in positions["instruments"]]
    etfs = {i["symbol"] for i in positions["instruments"] if i["symbol"] == "SPY"}
    now = datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0)
    out = {"schema": "club-dividends.v1", "retrieved_at_utc": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
           "source": SOURCE, "symbols": {}, "notes": {}}
    for s in symbols:
        try:
            events, note = one(s, "e" if s in etfs else "s")
        except Exception as e:
            sys.exit(f"{s}: dividend fetch failed ({e}); nothing written")
        out["symbols"][s] = events
        if note:
            out["notes"][s] = note
        print(f"{s}: {len(events)} dividend events")
        time.sleep(0.4)
    OUT.write_text(json.dumps(out, indent=1), encoding="utf-8")
    print(f"wrote {OUT}")


if __name__ == "__main__":
    main()
