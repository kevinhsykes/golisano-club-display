"""Write data/source/dividends.json: per-share cash dividends since the Sept 22, 2026 statement.

The Sept 22, 2026 statement is the only brokerage statement on record (decision D12), so public
data is the source of record for dividends:
  - ex-dividend date and amount per share: Yahoo Finance chart API (`events=div`), the same
    service tools/snapshot_quotes.py uses for prices;
  - pay, record and declaration dates: Nasdaq's dividend history API (api.nasdaq.com), matched
    on the ex-date. When Nasdaq has no row, pay_date stays null and the pages say "pay date not
    found" rather than guessing. StockAnalysis's dividend table fills a pay date Nasdaq does not have.
Every fetch that fails is printed as "FETCH FAILED" and makes the script exit with status 1, so a
missing source is never silent. Yahoo failing for any symbol writes nothing (no file with holes).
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


FAILED = []      # every fetch that failed, printed at the end; any entry makes the exit status 1


def fetch_failed(what):
    FAILED.append(what)
    print(f"FETCH FAILED {what}", file=sys.stderr)


def nasdaq_rows(sym, etf):
    n = sym.replace("/", ".")
    try:
        r = get(f"https://api.nasdaq.com/api/quote/{n}/dividends?assetclass={'etf' if etf else 'stocks'}")
        rows = ((r.get("data") or {}).get("dividends") or {}).get("rows") or []
    except Exception as e:
        fetch_failed(f"{sym}: Nasdaq dividend history ({type(e).__name__}: {e})")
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
        fetch_failed(f"{sym}: StockAnalysis dividend history ({type(e).__name__}: {e})")
        return {}, url
    t = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", page))
    iso = lambda x: datetime.datetime.strptime(x, "%b %d, %Y").date().isoformat()
    D = r"([A-Z][a-z]{2} \d{1,2}, \d{4})"
    out = {}
    for m in re.finditer(D + r" \$([\d.]+) " + D + " " + D, t):
        out.setdefault(iso(m.group(1)), {"record_date": iso(m.group(3)), "pay_date": iso(m.group(4)), "amount": m.group(2)})
    return out, url


def main():
    previous = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else {}
    known = {(e["symbol"], e["ex_date"]): e for e in previous.get("events", [])}
    if "--if-needed" in sys.argv and previous.get("retrieved_at_utc"):
        # A pre-market or holiday refresh must not use up the next session's fetch.
        from extras import et_date, et_open_utc
        quotes = json.loads((ROOT / "data/source/quotes-current.json").read_text(encoding="utf-8"))
        session = et_date(max(q["provider_update_at_utc"] for q in quotes["quotes"]))
        if previous["retrieved_at_utc"] >= et_open_utc(session):
            print(f"Dividends already fetched for {session}")
            return
    positions = json.loads((ROOT / "data" / "source" / "positions.json").read_text(encoding="utf-8"))
    profiles = {p["symbol"]: p for p in json.loads((ROOT / "data" / "source" / "instrument-profiles.json").read_text())["instruments"]}
    now = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    events, failed = [], []
    for sym in symbols_ever(positions):
        try:
            divs = [d for d in yahoo_divs(sym) if d["ex_date"] > STATEMENT_DATE]
        except Exception as e:
            fetch_failed(f"{sym}: Yahoo dividend events ({type(e).__name__}: {e})")
            failed.append(sym)
            continue
        # Keep confirmed dates and their sources. Only look up new or incomplete payments.
        pending = []
        for d in divs:
            old = known.get((sym, d["ex_date"]))
            if old and old.get("pay_date") and old["amount_per_share"] == d["amount"]:
                events.append(old)
            else:
                pending.append(d)
        divs = pending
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
                           # Each source the row's dates came from, and only those.
                           "source_urls": [f"https://finance.yahoo.com/quote/{sym.replace('/', '-')}/history/?filter=div",
                                           sa_url if from_sa else
                                           f"https://www.nasdaq.com/market-activity/{'etf' if etf else 'stocks'}/{sym.replace('/', '.').lower()}/dividend-history"]})
        time.sleep(0.4)
    if failed:
        # Keep the previous file rather than write a history with holes in it.
        sys.exit(f"dividend events unavailable for {failed}; nothing written")
    missing = known.keys() - {(e["symbol"], e["ex_date"]) for e in events}
    if missing:
        sys.exit(f"Yahoo omitted previously saved dividend events {sorted(missing)}; nothing written")
    doc = {"schema": "club-dividends.v1", "retrieved_at_utc": now, "since": STATEMENT_DATE,
           "note": "Public per-share cash dividends for every symbol held since the statement. The Sept 22 statement "
                   "is the only one on record (D12), so there is no brokerage statement to check against; build.py "
                   "multiplies by the shares held at the start of each ex-date.",
           "events": sorted(events, key=lambda e: (e["ex_date"], e["symbol"]))}
    tmp = OUT.with_suffix(".tmp")
    tmp.write_text(json.dumps(doc, indent=1) + "\n", encoding="utf-8")
    tmp.replace(OUT)
    print(f"wrote {len(events)} dividend events for {len(symbols_ever(positions))} symbols to {OUT}")
    if FAILED:
        sys.exit(f"{len(FAILED)} fetch(es) failed; rows without a pay date say so:\n  " + "\n  ".join(FAILED))


if __name__ == "__main__":
    main()
