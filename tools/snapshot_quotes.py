"""Refresh data/source/quotes-current.json, data/source/exit-quotes.json and web/api/quotes.

This is a SNAPSHOT for internal club review and demos. It is not a licensed live feed for a
public screen; the licensed path is the Cloudflare Worker (worker/index.js) on Twelve Data or
Tiingo.

Two files, because they answer different questions:

  quotes-current.json   one quote per holding. Everything the portfolio is valued from.
  exit-quotes.json      one quote per symbol the club sold out of in the last 90 days, so
                        "since we sold" can say what the stock did afterwards instead of
                        showing a dash. Never valued: no portfolio figure uses these.

Run:  python3 tools/snapshot_quotes.py            both files
      python3 tools/snapshot_quotes.py --exits-only   only exit-quotes.json (leaves the
                                                       holdings snapshot and its history alone)
then   python3 build.py && python3 build.py --public --out web/data/portfolio.public.json
"""
import datetime
import json
import sys
import time
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from holdings import current_symbols, exited_symbols  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "data" / "source"
API = ROOT / "web" / "api" / "quotes"
UA = {"User-Agent": "Mozilla/5.0"}


def yahoo(sym):
    y = sym.replace("/", "-")
    req = urllib.request.Request(f"https://query1.finance.yahoo.com/v8/finance/chart/{y}?interval=1d&range=1d", headers=UA)
    return json.load(urllib.request.urlopen(req, timeout=15))["chart"]["result"][0]["meta"]


def quote_rows(symbols, now):
    """`now` is the ISO UTC collection time; each row carries it as retrieved_at_utc."""
    f = lambda d: d.strftime("%Y-%m-%dT%H:%M:%SZ")
    rows = []
    for s in symbols:
        try:
            m = yahoo(s)
        except Exception as e:  # name the symbol; nothing is written
            sys.exit(f"{s}: quote fetch failed ({e}); nothing written")
        t = datetime.datetime.fromtimestamp(m["regularMarketTime"], datetime.timezone.utc)
        rows.append({
            "symbol": s, "price": f"{m['regularMarketPrice']:.2f}",
            "previous_close": f"{(m.get('regularMarketPreviousClose') or m.get('previousClose') or m['chartPreviousClose']):.2f}",
            "currency": m.get("currency", "USD"), "provider_update_at_utc": f(t), "retrieved_at_utc": now,
            "session": "regular" if m.get("currentTradingPeriod") and m["currentTradingPeriod"]["regular"]["start"] <= m["regularMarketTime"] < m["currentTradingPeriod"]["regular"]["end"] else "closed",
            "provider": "Yahoo Finance (snapshot)", "source_url": f"https://finance.yahoo.com/quote/{s.replace('/', '-')}/",
            "delay_label": "Snapshot of Yahoo Finance's quote page; personal-use data, not licensed for public display",
        })
        time.sleep(0.3)
    return rows


def main(exits_only=False):
    positions = json.loads((SRC / "positions.json").read_text(encoding="utf-8"))
    held = current_symbols(positions)  # statement holdings plus recorded trades
    if "SPY" not in held:
        held.append("SPY")  # the benchmark is quoted even if the club sells all of it
    exits = [s for s in exited_symbols(positions) if s not in held]
    now = datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0).strftime("%Y-%m-%dT%H:%M:%SZ")
    note = "Snapshot for internal club review and demos; not a licensed feed for public display."

    exit_rows = quote_rows(exits, now) if exits else []
    if exits:
        (SRC / "exit-quotes.json").write_text(json.dumps({
            "schema": "portfolio-exit-quotes.v1", "collected_at_utc": now, "quotes": exit_rows,
            "window_days": 90, "note": note + " Priced so a sale can show what the stock did afterwards.",
        }, indent=1), encoding="utf-8")
        print(f"wrote {len(exit_rows)} exit quotes ({', '.join(exits)}), collected {now}")
    elif not exits_only:
        print("no sold-out symbols inside the 90-day window; exit-quotes.json not written")

    if exits_only:
        return
    rows = quote_rows(held, now)
    if len(rows) != len(held):
        sys.exit(f"got {len(rows)} of {len(held)} quotes; nothing written")
    # An unusable previous snapshot must not block a fresh one: skip archiving it and say so.
    try:
        old = json.loads((SRC / "quotes-current.json").read_text(encoding="utf-8"))
        old_at = old["collected_at_utc"]
        if not isinstance(old_at, str) or not old.get("quotes"):
            raise ValueError("no collected_at_utc or quotes")
    except (OSError, ValueError, KeyError, TypeError) as e:
        print(f"previous quotes-current.json unusable ({type(e).__name__}: {e}); not archived", file=sys.stderr)
        old, old_at = None, None
    hist_path = SRC / "historical-quotes.json"
    hist = json.loads(hist_path.read_text(encoding="utf-8"))
    # Keep one saved snapshot per day in history (the last one for that day wins).
    if old and old_at[:10] != now[:10] and old_at not in [h["collected_at_utc"] for h in hist]:
        hist.append(old)
        hist_path.write_text(json.dumps(hist, indent=1), encoding="utf-8")
    (SRC / "quotes-current.json").write_text(json.dumps(
        {"schema": "portfolio-quotes.v1", "collected_at_utc": now, "quotes": rows, "note": note}, indent=1), encoding="utf-8")
    # Static stand-in for the Worker's /api/quotes so the pages work without Cloudflare.
    api = {"schema": "portfolio-quotes.v1", "collected_at_utc": now,
           "quotes": [{k: q[k] for k in ("symbol", "price", "previous_close", "provider_update_at_utc", "retrieved_at_utc", "session", "provider", "source_url")} for q in rows],
           "meta": None, "health": {"attempted_at_utc": now, "provider": "yahoo-snapshot", "ok": True}}
    API.parent.mkdir(parents=True, exist_ok=True)
    API.write_text(json.dumps(api, indent=1), encoding="utf-8")
    print(f"wrote {len(rows)} quotes, collected {now}, newest quote {max(q['provider_update_at_utc'] for q in rows)}")


if __name__ == "__main__":
    main(exits_only="--exits-only" in sys.argv)
