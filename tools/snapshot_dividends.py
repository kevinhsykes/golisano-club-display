"""Write data/source/dividends.json: per-share cash dividends since the Sept 22, 2026 statement.

Dividends are worked out from public records (ex-dates and amounts x shares held). The only
brokerage statement on record is from Sept 22, so they are not checked against a statement.
Sources:
  - ex-dividend date and amount per share: Yahoo Finance chart API (`events=div`), the same
    service tools/snapshot_quotes.py uses for prices;
  - pay, record and declaration dates: Nasdaq's dividend history API (api.nasdaq.com), matched
    on the ex-date; for symbols Nasdaq does not list (NYSE), StockAnalysis's dividend history.
    When neither has a row, pay_date stays null and the pages say so rather than guessing.
These are scraped public pages with the same public-display licensing question as the prices
(decision O2). A failed fetch is printed as a WARNING and nothing is written.
This file holds only public per-share facts. build.py multiplies each amount by the shares the
club held at the start of the ex-dividend date (tools/holdings.py), so a buy on the ex-date does
not qualify and a sale on the ex-date still does.

Run:  python3 tools/snapshot_dividends.py     (every symbol held at any time since the statement)
"""
import datetime
import json
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from holdings import symbols_ever, STATEMENT_DATE  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "source" / "dividends.json"
UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/120 Safari/537.36",
      "Accept": "application/json"}


YAHOO_UA = {"User-Agent": "Mozilla/5.0"}   # the header tools/snapshot_quotes.py uses; Yahoo refuses some others


def get(url, headers=UA, tries=3):
    for i in range(tries):
        try:
            return json.load(urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=20))
        except urllib.error.HTTPError as e:
            if e.code != 429 or i == tries - 1:
                raise
            time.sleep(3 * (i + 1))


def yahoo_divs(sym):
    y = sym.replace("/", "-")
    p1 = int(datetime.datetime.fromisoformat(STATEMENT_DATE + "T00:00:00+00:00").timestamp())
    p2 = int(time.time()) + 86400
    r = get(f"https://query1.finance.yahoo.com/v8/finance/chart/{y}?interval=1d&period1={p1}&period2={p2}&events=div", YAHOO_UA)
    res = r["chart"]["result"][0]
    tz = res["meta"].get("exchangeTimezoneName", "America/New_York")
    from zoneinfo import ZoneInfo
    out = []
    for v in ((res.get("events") or {}).get("dividends") or {}).values():
        ex = datetime.datetime.fromtimestamp(v["date"], ZoneInfo(tz)).date().isoformat()
        out.append({"ex_date": ex, "amount": f"{v['amount']:.4f}".rstrip("0").rstrip(".")})
    return sorted(out, key=lambda d: d["ex_date"])


def nasdaq_rows(sym, etf):
    n = sym.replace("/", ".")
    try:
        r = get(f"https://api.nasdaq.com/api/quote/{n}/dividends?assetclass={'etf' if etf else 'stocks'}")
        rows = ((r.get("data") or {}).get("dividends") or {}).get("rows") or []
    except Exception as e:
        print(f"WARNING {sym}: Nasdaq dividend history unavailable ({e})", file=sys.stderr)
        return {}
    iso = lambda s: None if not s or s == "N/A" else datetime.datetime.strptime(s, "%m/%d/%Y").date().isoformat()
    return {iso(x["exOrEffDate"]): {"pay_date": iso(x.get("paymentDate")), "record_date": iso(x.get("recordDate")),
                                     "declared_date": iso(x.get("declarationDate")), "nasdaq_amount": x.get("amount")}
            for x in rows if x.get("exOrEffDate")}


def stockanalysis_rows(sym, etf):
    """Pay and record dates from StockAnalysis's dividend history table, keyed by ex-date. Used when
    Nasdaq has no row (Nasdaq lists dividend history for Nasdaq-listed symbols only)."""
    import re
    url = f"https://stockanalysis.com/{'etf' if etf else 'stocks'}/{sym.replace('/', '.').lower()}/dividend/"
    try:
        page = urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=20).read().decode("utf-8", "replace")
    except Exception as e:
        print(f"WARNING {sym}: StockAnalysis dividend history unavailable ({e})", file=sys.stderr)
        return {}, url
    t = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", page))
    iso = lambda x: datetime.datetime.strptime(x, "%b %d, %Y").date().isoformat()
    D = r"([A-Z][a-z]{2} \d{1,2}, \d{4})"
    out = {}
    for m in re.finditer(D + r" \$([\d.]+) " + D + " " + D, t):
        out.setdefault(iso(m.group(1)), {"record_date": iso(m.group(3)), "pay_date": iso(m.group(4)), "amount": m.group(2)})
    return out, url


def main():
    positions = json.loads((ROOT / "data" / "source" / "positions.json").read_text(encoding="utf-8"))
    profiles = {p["symbol"]: p for p in json.loads((ROOT / "data" / "source" / "instrument-profiles.json").read_text())["instruments"]}
    now = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    events, failed = [], []
    for sym in symbols_ever(positions):
        try:
            divs = [d for d in yahoo_divs(sym) if d["ex_date"] > STATEMENT_DATE]
        except Exception as e:
            print(f"WARNING {sym}: Yahoo dividend events unavailable ({e})", file=sys.stderr)
            failed.append(sym)
            continue
        etf = profiles.get(sym, {}).get("type") == "etf"
        extra = nasdaq_rows(sym, etf) if divs else {}
        sa, sa_url = ({}, None)
        if divs and any(d["ex_date"] not in extra for d in divs):
            sa, sa_url = stockanalysis_rows(sym, etf)
        for d in divs:
            n = extra.get(d["ex_date"], {})
            from_sa = not n and d["ex_date"] in sa
            if from_sa:
                n = {"pay_date": sa[d["ex_date"]]["pay_date"], "record_date": sa[d["ex_date"]]["record_date"], "declared_date": None}
            events.append({"symbol": sym, "ex_date": d["ex_date"], "amount_per_share": d["amount"],
                           "pay_date": n.get("pay_date"), "record_date": n.get("record_date"),
                           "declared_date": n.get("declared_date"),
                           "source": "Ex-date and amount: Yahoo Finance chart API (events=div). "
                                     + ("Pay and record dates: StockAnalysis dividend history (stockanalysis.com)." if from_sa else
                                        "Pay, record and declaration dates: Nasdaq dividend history (api.nasdaq.com)."
                                        if n else "Pay date not found on Nasdaq's or StockAnalysis's dividend history."),
                           # The URLs of the sources actually used for this row, in the order the text names them.
                           "source_urls": [f"https://finance.yahoo.com/quote/{sym.replace('/', '-')}/history/?filter=div"]
                                          + ([sa_url] if from_sa else
                                             [f"https://www.nasdaq.com/market-activity/{'etf' if etf else 'stocks'}/{sym.replace('/', '.').lower()}/dividend-history"] if n else [])})
        time.sleep(0.4)
    if failed:
        # Keep the previous file rather than write a history with holes in it.
        sys.exit(f"dividend events unavailable for {failed}; nothing written")
    doc = {"schema": "club-dividends.v1", "retrieved_at_utc": now, "since": STATEMENT_DATE,
           "note": "Public per-share cash dividends for every symbol held since the statement. build.py multiplies "
                   "them by the shares held at the start of each ex-date. The only brokerage statement on record is "
                   "from Sept 22, so they are not checked against a statement.",
           "events": sorted(events, key=lambda e: (e["ex_date"], e["symbol"]))}
    OUT.write_text(json.dumps(doc, indent=1) + "\n", encoding="utf-8")
    print(f"wrote {len(events)} dividend events for {len(symbols_ever(positions))} symbols to {OUT}")


if __name__ == "__main__":
    main()
