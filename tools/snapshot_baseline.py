"""Record the Sept 22, 2026 baseline projection in data/source/projections.json (no hindsight).

Every input is one that existed on Sept 22, 2026, with a dated source:
  - beta: daily closes for the year ending Sept 21, 2026 (the last close before the 9:45 AM ET
    statement), from the Yahoo Finance chart API, vs SPY over the same dates (tools/risk.py);
  - risk-free rate: the 1-year Treasury constant-maturity yield for Sept 22, 2026 (U.S. Treasury
    daily par yield curve);
  - market risk premium: Aswath Damodaran's implied ERP for the start of the latest month before
    Sept 22 (Sept 1, 2026), column "ERP (T12 m with sustainable payout)" of his monthly history
    ERPbymonth.xlsx: the same series as his home-page headline used for the Dec 9 record;
  - analysts' consensus target: Yahoo Finance's analysis page (financialData.targetMeanPrice) in
    the newest Wayback Machine capture on or before Sept 22, 2026. A symbol with no such capture
    gets no target and is left out of the analyst figure; today's targets are never used.
Prices: statement symbols use the statement price (market value / shares, 9:45 AM ET Sept 22);
symbols bought later use their Sept 21, 2026 close, the price the Sept 22 target was set against.

Run:  python3 tools/snapshot_baseline.py [--replace]      (about 2 minutes; Wayback is slow)
"""
import csv
import datetime
import io
import json
import re
import sys
import time
import urllib.error
import urllib.request
import zipfile
import gzip
from decimal import Decimal
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parent))
from holdings import symbols_ever  # noqa: E402
import risk  # noqa: E402
import erp  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "data" / "source"
OUT = SRC / "projections.json"
DAY = "2026-09-22"
AS_OF = "2026-09-22T13:45:00Z"
ET = ZoneInfo("America/New_York")
PLAIN = {"User-Agent": "Mozilla/5.0"}


def get(url, tries=4, raw=False):
    for i in range(tries):
        try:
            body = urllib.request.urlopen(urllib.request.Request(url, headers=PLAIN), timeout=60).read()
            if body[:2] == b"\x1f\x8b":
                body = gzip.decompress(body)
            return body if raw else body.decode("utf-8", "replace")
        except (urllib.error.URLError, TimeoutError) as e:
            if i == tries - 1:
                raise
            time.sleep(4 * (i + 1))


def closes_until(sym, start="2025-09-21", end="2026-09-22"):
    """[(date, close)] for start <= date < end (end exclusive: closes through Sept 21)."""
    y = sym.replace("/", "-")
    p1 = int(datetime.datetime.fromisoformat(start + "T00:00:00-04:00").timestamp())
    p2 = int(datetime.datetime.fromisoformat(end + "T00:00:00-04:00").timestamp())
    r = json.loads(get(f"https://query1.finance.yahoo.com/v8/finance/chart/{y}?interval=1d&period1={p1}&period2={p2}"))["chart"]["result"][0]
    pts = [(datetime.datetime.fromtimestamp(t, ET).date(), float(c)) for t, c in zip(r["timestamp"], r["indicators"]["quote"][0]["close"]) if c]
    return [p for p in pts if p[0].isoformat() < end]


def treasury_1y(day):
    y = day[:4]
    url = (f"https://home.treasury.gov/resource-center/data-chart-center/interest-rates/daily-treasury-rates.csv/{y}/all"
           f"?type=daily_treasury_yield_curve&field_tdr_date_value={y}&page&_format=csv")
    mdy = datetime.date.fromisoformat(day).strftime("%m/%d/%Y")
    row = next(r for r in csv.DictReader(io.StringIO(get(url))) if r["Date"] == mdy)
    return {"value": str(Decimal(row["1 Yr"]) / 100), "date": day, "series": "1-year Treasury constant maturity (par yield curve)",
            "source": "U.S. Treasury, Daily Treasury Par Yield Curve Rates", "source_url": url}


def damodaran_month(day):
    url = "https://pages.stern.nyu.edu/~adamodar/pc/implprem/ERPbymonth.xlsx"
    z = zipfile.ZipFile(io.BytesIO(get(url, raw=True)))
    strs = ["".join(re.findall(r"<t[^>]*>([^<]*)</t>", x)) for x in re.findall(r"<si>(.*?)</si>", z.read("xl/sharedStrings.xml").decode(), re.S)]
    base = datetime.date(1904, 1, 1) if 'date1904="1"' in z.read("xl/workbook.xml").decode() else datetime.date(1899, 12, 30)
    rows = re.findall(r"<row [^>]*>(.*?)</row>", z.read("xl/worksheets/sheet1.xml").decode(), re.S)
    def cells(r):
        out = {}
        for c, a, v in re.findall(r'<c r="([A-Z]+)\d+"([^>]*?)(?:/>|>(?:<f[^>]*>[^<]*</f>|<f[^>]*/>)?(?:<v>([^<]*)</v>)?</c>)', r):
            out[c] = strs[int(v)] if 't="s"' in a and v else v
        return out
    head = cells(rows[0])
    col = next(k for k, v in head.items() if v.startswith("ERP (T12 m with sustainable payout)"))
    best = None
    for r in rows[1:]:
        c = cells(r)
        try:
            d = base + datetime.timedelta(days=float(c["A"]))
        except (KeyError, ValueError):
            continue
        if d.isoformat() <= day and c.get(col):
            best = (d, c[col])
    d, v = best
    return {"value": str(Decimal(v).quantize(Decimal("1e-4"))), "date": d.isoformat(),
            "series": f"Implied equity risk premium, US, start of month ({head[col]})",
            "source": "Aswath Damodaran, NYU Stern, implied ERP by month (ERPbymonth.xlsx)", "source_url": url}


def cdx(url, day):
    try:
        rows = json.loads(get(f"http://web.archive.org/cdx/search/cdx?url={urllib.request.quote(url, safe='')}&from=20260301&to={day.replace('-', '')}235959&output=json&fl=timestamp,original&filter=statuscode:200") or "[]")
    except Exception as e:
        print(f"CDX query failed for {url} ({e})", file=sys.stderr)
        rows = []
    time.sleep(1.5)
    return [tuple(r) for r in rows[1:]]


def parse_yahoo(page):
    page = page.replace('\\"', '"')
    m = re.search(r'"targetMeanPrice":\{"raw":([\d.]+)', page)
    if not m:
        return None
    blk = page[max(0, m.start() - 600):m.start() + 1500]
    num = lambda k: (re.search(rf'"{k}":\{{"raw":([\d.]+)', blk) or [None, None])[1]
    return {"mean": m.group(1), "median": num("targetMedianPrice"), "low": num("targetLowPrice"), "high": num("targetHighPrice"),
            "analysts": int(float(num("numberOfAnalystOpinions") or 0)) or None,
            "source": "Yahoo Finance (financialData.targetMeanPrice)"}


def parse_tipranks(page):
    t = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", page))
    m = re.search(r"average price target is \$([\d,.]+) with a high forecast of \$([\d,.]+) and a low forecast of \$([\d,.]+)", t)
    if not m:
        return None
    n = re.search(r"[Bb]ased on (\d+) Wall Street analysts", t)
    c = lambda x: x.replace(",", "")
    return {"mean": c(m.group(1)), "median": None, "high": c(m.group(2)), "low": c(m.group(3)),
            "analysts": int(n.group(1)) if n else None, "source": "TipRanks forecast page (average price target)"}


def wayback_target(sym, day):
    """Newest archived consensus target on or before `day`: Yahoo's analysis or quote page first, then
    TipRanks. Every result keeps its capture time and archive URL. None when nothing dated exists."""
    y = sym.replace("/", "-")
    yahoo = [u for v in (f"finance.yahoo.com/quote/{y}/analysis/", f"finance.yahoo.com/quote/{y}/analysis", f"finance.yahoo.com/quote/{y}/", f"finance.yahoo.com/quote/{y}") for u in cdx(v, day)]
    tip = cdx(f"www.tipranks.com/stocks/{y.lower().replace('-', '.')}/forecast", day)
    tried = 0
    for (ts, orig), parse in sorted([(c, parse_yahoo) for c in yahoo] + [(c, parse_tipranks) for c in tip], key=lambda x: x[0][0], reverse=True):
        if tried >= 6:
            break
        tried += 1
        try:
            page = get(f"http://web.archive.org/web/{ts}id_/{orig}")
        except Exception:
            continue
        got = parse(page)
        time.sleep(1.5)
        if not got:
            continue
        cap = datetime.datetime.strptime(ts, "%Y%m%d%H%M%S").replace(tzinfo=datetime.timezone.utc)
        return got | {"captured_utc": cap.strftime("%Y-%m-%dT%H:%M:%SZ"), "source": got["source"] + ", Wayback Machine capture",
                      "source_url": f"https://web.archive.org/web/{ts}/{orig}"}
    return None


def main(replace):
    positions = json.loads((SRC / "positions.json").read_text(encoding="utf-8"))
    doc = json.loads(OUT.read_text()) if OUT.exists() else {"schema": "club-projections.v1", "records": []}
    if any(r["date"] == DAY for r in doc["records"]) and not replace:
        print(f"the {DAY} baseline is already recorded; pass --replace to overwrite it")
        return
    with open(SRC / "statement-20260922.csv", newline="", encoding="utf-8") as fh:
        stmt = {r["symbol"]: r for r in csv.DictReader(fh)}
    total = sum(Decimal(r["statement_market_value"]) for r in stmt.values())
    rf, erp_ = treasury_1y(DAY), erp.premium_on(DAY)
    market = closes_until("SPY")
    rows = []
    for s in symbols_ever(positions):
        pts = market if s == "SPY" else closes_until(s)
        b, n = risk.beta(pts, market)
        if s in stmt:
            price = (Decimal(stmt[s]["statement_market_value"]) / Decimal(stmt[s]["shares"])).quantize(Decimal("1e-4"))
            price_note, weight = "statement price, 9:45 AM ET Sept 22, 2026", str((Decimal(stmt[s]["statement_market_value"]) / total).quantize(Decimal("1e-6")))
        else:
            price = Decimal(str(pts[-1][1])).quantize(Decimal("1e-4"))
            price_note, weight = f"close on {pts[-1][0].isoformat()} (not held on Sept 22)", "0"
        target = None if s == "SPY" else wayback_target(s, DAY)
        rows.append({"symbol": s, "price": str(price), "price_note": price_note, "weight": weight,
                     "beta": None if b is None else f"{b:.4f}", "beta_returns": n,
                     "beta_window": f"{pts[0][0].isoformat()} to {pts[-1][0].isoformat()}",
                     "target": target,
                     "target_note": None if target else ("Funds have no analyst price target" if s == "SPY" else "No Wayback capture with a consensus target on or before Sept 22, 2026"),
                     "implied_return": None if not target else str((Decimal(target["mean"]) / price - 1).quantize(Decimal("1e-6"))),
                     "capm_return": None if b is None else str((Decimal(rf["value"]) + Decimal(f"{b:.6f}") * Decimal(erp_["value"])).quantize(Decimal("1e-6")))})
        print(f"{s}: beta {rows[-1]['beta']} ({n}), target {target and target['mean']} {target and target['captured_utc']}", file=sys.stderr)
    rec = {"date": DAY, "kind": "baseline", "as_of_utc": AS_OF,
           "recorded_at_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
           "horizon_days": 365, "risk_free": rf, "market_premium": erp_,
           "beta_method": risk.METHOD + " Window: the year of daily closes ending Sept 21, 2026 (Yahoo Finance chart API).",
           "notes": ["Recorded after the fact from sources dated on or before Sept 22, 2026; no later data is used.",
                     "Analyst targets are price targets: their implied return leaves out dividends.",
                     "Weights are the Sept 22 statement market values; symbols bought later have weight 0 here and enter the scorecard when bought."],
           "holdings": rows}
    doc["records"] = sorted([r for r in doc["records"] if r["date"] != DAY] + [rec], key=lambda r: r["date"])
    OUT.write_text(json.dumps(doc, indent=1) + "\n", encoding="utf-8")
    cov = sum(Decimal(r["weight"]) for r in rows if r["target"])
    print(f"recorded baseline {DAY}: rf {rf['value']}, premium {erp_['value']} ({erp_['date']}), analyst coverage {cov:.1%} of the statement value")


if __name__ == "__main__":
    main("--replace" in sys.argv[1:])
