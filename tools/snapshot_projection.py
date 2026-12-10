"""Record today's projection for each holding in data/source/projections.json (append-only).

Two public, dated expectations per holding, so the club can later ask "are we beating what
analysts and beta predicted?":
  1. Analysts' consensus 12-month price target (mean of the targets Nasdaq.com lists,
     api.nasdaq.com/api/analyst/<SYMBOL>/targetprice) and its implied price return.
  2. A CAPM expected return: risk-free rate + beta x market risk premium, where
       risk-free = the 1-year Treasury constant-maturity yield for the newest date on the US
                   Treasury's daily par yield curve (home.treasury.gov), matching the 12-month horizon;
       premium   = Aswath Damodaran's implied equity risk premium for the US, one series for every
                   record (tools/erp.py: ERPbymonth.xlsx, "ERP (T12 m with sustainable payout)");
       beta      = tools/risk.py (daily returns vs SPY over the past year of saved closes).
The record keeps the price, weight and every input with its source and date, and is never edited
afterwards: a later run adds a new dated record (one per day; --replace overwrites today's).

Run:  python3 tools/snapshot_projection.py [--replace]
      python3 tools/snapshot_projection.py --add-medians YYYY-MM-DD   (add StockAnalysis medians to a record)
"""
import csv
import datetime
import io
import json
import re
import sys
import time
import urllib.request
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from holdings import holdings_at  # noqa: E402
import risk  # noqa: E402
import erp  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "data" / "source"
OUT = SRC / "projections.json"
HISTORY = ROOT / "web" / "data" / "history"
BROWSER = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/120 Safari/537.36", "Accept": "application/json"}
PLAIN = {"User-Agent": "Mozilla/5.0"}


FAILED = []      # every fetch that failed; printed at the end, and the exit status is 1


def fetch_failed(what):
    FAILED.append(what)
    print(f"FETCH FAILED {what}", file=sys.stderr)


def fetch(url, headers):
    return urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=25).read().decode("utf-8", "replace")


def treasury_1y(year):
    url = (f"https://home.treasury.gov/resource-center/data-chart-center/interest-rates/daily-treasury-rates.csv/{year}/all"
           f"?type=daily_treasury_yield_curve&field_tdr_date_value={year}&page&_format=csv")
    rows = list(csv.DictReader(io.StringIO(fetch(url, PLAIN))))
    row = rows[0]   # newest first
    d = datetime.datetime.strptime(row["Date"], "%m/%d/%Y").date().isoformat()
    return {"value": str(Decimal(row["1 Yr"]) / 100), "date": d, "series": "1-year Treasury constant maturity (par yield curve)",
            "source": "U.S. Treasury, Daily Treasury Par Yield Curve Rates", "source_url": url.split("?")[0].replace(".csv/" + str(year) + "/all", "")}


def stockanalysis_target(sym):
    """Low, average, MEDIAN and high 12-month targets and the analyst count from StockAnalysis's forecast
    page (S&P Global data). The median keeps one very wide target from dominating the average."""
    n = sym.replace("/", ".").lower()
    url = f"https://stockanalysis.com/stocks/{n}/forecast/"
    try:
        t = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", fetch(url, BROWSER)))
    except Exception as e:
        fetch_failed(f"{sym}: StockAnalysis forecast ({type(e).__name__}: {e})")
        return None
    m = re.search(r"Target Low Average Median High Price \$([\d,.]+) \$([\d,.]+) \$([\d,.]+) \$([\d,.]+)", t)
    k = re.search(r"([\d,]+) analysts? polled by ([^,]+?),", t)
    if not m:
        fetch_failed(f"{sym}: StockAnalysis forecast page has no target table (page layout changed?)")
        return None
    c = lambda x: x.replace(",", "")
    return {"low": c(m.group(1)), "mean": c(m.group(2)), "median": c(m.group(3)), "high": c(m.group(4)),
            "analysts": int(c(k.group(1))) if k else None, "data_from": k.group(2).strip() if k else None,
            "source": "StockAnalysis forecast page", "source_url": url}


def add_medians(day):
    """Add StockAnalysis targets (with medians) to the record of `day` without changing any recorded field."""
    doc = json.loads(OUT.read_text())
    rec = next(r for r in doc["records"] if r["date"] == day)
    now = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    for h in rec["holdings"]:
        if h["symbol"] == "SPY" or h.get("target_sa"):
            continue
        sa = stockanalysis_target(h["symbol"])
        if sa:
            sa["retrieved_utc"] = now
            sa["median_implied_return"] = str((Decimal(sa["median"]) / Decimal(h["price"]) - 1).quantize(Decimal("1e-6")))
            h["target_sa"] = sa
        time.sleep(0.8)
    rec.setdefault("corrections", []).append(f"{now[:10]}: StockAnalysis targets with medians added as target_sa (retrieved {now}); recorded fields unchanged.")
    OUT.write_text(json.dumps(doc, indent=1) + "\n", encoding="utf-8")
    print(f"added medians to {sum(1 for h in rec['holdings'] if h.get('target_sa'))} holdings of the {day} record")
    if FAILED:
        sys.exit(f"{len(FAILED)} fetch(es) failed:\n  " + "\n  ".join(FAILED))


def nasdaq_target(sym):
    n = sym.replace("/", ".")
    url = f"https://api.nasdaq.com/api/analyst/{n}/targetprice"
    try:
        doc = json.loads(fetch(url, BROWSER))
    except Exception as e:
        fetch_failed(f"{sym}: Nasdaq analyst target ({type(e).__name__}: {e})")
        return None, f"Nasdaq target unavailable ({type(e).__name__})"
    c = (doc.get("data") or {}).get("consensusOverview")
    if not c or not c.get("priceTarget"):
        return None, "Nasdaq lists no analyst price target"
    return {"mean": str(c["priceTarget"]), "low": str(c.get("lowPriceTarget")), "high": str(c.get("highPriceTarget")),
            "buy": c.get("buy"), "hold": c.get("hold"), "sell": c.get("sell"),
            "source": "Nasdaq.com analyst consensus price target", "source_url": f"https://www.nasdaq.com/market-activity/stocks/{n.lower()}/price-target"}, None


def main(replace):
    positions = json.loads((SRC / "positions.json").read_text(encoding="utf-8"))
    quotes = {q["symbol"]: q for q in json.loads((SRC / "quotes-current.json").read_text())["quotes"]}
    cal = json.loads((SRC / "xnys-calendar.json").read_text())
    shares, _ = holdings_at(positions)
    as_of = max(q["provider_update_at_utc"] for q in quotes.values())
    today = as_of[:10]
    doc = json.loads(OUT.read_text()) if OUT.exists() else {"schema": "club-projections.v1", "records": []}
    if any(r["date"] == today for r in doc["records"]) and not replace:
        print(f"a projection for {today} is already recorded; pass --replace to overwrite it")
        return
    rf, erp_ = treasury_1y(today[:4]), erp.premium_on(today)
    market = risk.one_year(risk.load_closes(HISTORY, risk.MARKET, cal) or [])
    values = {s: shares[s] * Decimal(quotes[s]["price"]) for s in shares}
    total = sum(values.values())
    rows = []
    for s in shares:
        pts = risk.load_closes(HISTORY, s, cal)
        b, n = risk.beta(risk.one_year(pts), market) if pts and market else (None, 0)
        target, why = (None, "Funds have no analyst price target") if s == "SPY" else nasdaq_target(s)
        if why and s != "SPY":
            print(f"WARNING {s}: {why}", file=sys.stderr)
        sa = None if s == "SPY" else stockanalysis_target(s)
        price = Decimal(quotes[s]["price"])
        rows.append({"symbol": s, "price": str(price), "weight": str((values[s] / total).quantize(Decimal("1e-6"))),
                     "beta": None if b is None else f"{b:.4f}", "beta_returns": n,
                     "target": target, "target_note": why,
                     "implied_return": None if not target else str((Decimal(target["mean"]) / price - 1).quantize(Decimal("1e-6"))),
                     "target_sa": None if not sa else sa | {"median_implied_return": str((Decimal(sa["median"]) / price - 1).quantize(Decimal("1e-6")))},
                     "capm_return": None if b is None else str((Decimal(rf["value"]) + Decimal(f"{b:.6f}") * Decimal(erp_["value"])).quantize(Decimal("1e-6")))})
        time.sleep(0.6)
    rec = {"date": today, "as_of_utc": as_of, "recorded_at_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
           "horizon_days": 365, "risk_free": rf, "market_premium": erp_,
           "beta_method": risk.METHOD,
           "notes": ["Analyst targets are price targets: their implied return leaves out dividends.",
                     "CAPM gives an expected total return (price plus dividends) for the holding's market risk alone.",
                     "Weights are each holding's share of the holdings' market value at as_of_utc; cash is not included."],
           "holdings": rows}
    doc["records"] = [r for r in doc["records"] if r["date"] != today] + [rec]
    OUT.write_text(json.dumps(doc, indent=1) + "\n", encoding="utf-8")
    covered = sum(1 for r in rows if r["target"])
    print(f"recorded projection {today}: rf {rf['value']} ({rf['date']}), premium {erp_['value']} ({erp_['date']}), "
          f"{covered} of {len(rows)} holdings with an analyst target")
    if FAILED:
        sys.exit(f"{len(FAILED)} fetch(es) failed; the record says which holdings lack a target:\n  " + "\n  ".join(FAILED))


if __name__ == "__main__":
    if "--add-medians" in sys.argv[1:]:
        add_medians(sys.argv[sys.argv.index("--add-medians") + 1])
    else:
        main("--replace" in sys.argv[1:])
