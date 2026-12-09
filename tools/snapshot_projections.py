"""Record what analysts and beta predict for each holding, so the club can check later.

Writes data/source/projections.json with one dated record. Each record holds

  inputs    the CAPM inputs and where each came from
  targets   the analysts' consensus 12-month price target per holding, with the number of
            analysts, the low/median/high range and the page it was read from

build.py turns a record into per-holding and portfolio numbers (implied return from the target,
CAPM expected return = risk-free + beta x market risk premium, both weighted by market value) and
compares every record with what actually happened since its date.

Sources
  analysts' targets   stockanalysis.com's forecast page for the symbol, which reports the
                      consensus polled by S&P Global. An ETF (SPY) has no analyst target.
  risk-free rate      U.S. Department of the Treasury, daily Treasury par yield curve, 10 Yr
  market risk premium Damodaran, "Implied Equity Risk Premiums by month" (ERPbymonth.xlsx),
                      latest row, column "ERP (T12m)"

Nothing here is advice and nothing is a forecast of the club's own results: it is what two
published, checkable inputs said on the record date.

Run:  python3 tools/snapshot_projections.py
"""
import csv
import datetime
import io
import json
import re
import sys
import time
import urllib.request
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "data" / "source"
OUT = SRC / "projections.json"
WEB_UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120 Safari/537.36"}
TREASURY = ("https://home.treasury.gov/resource-center/data-chart-center/interest-rates/daily-treasury-rates.csv/"
            "{year}/all?type=daily_treasury_yield_curve&field_tdr_date_value={year}&page&_format=csv")
ERP_URL = "https://pages.stern.nyu.edu/~adamodar/pc/implprem/ERPbymonth.xlsx"
NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"


def _get(url, ua=WEB_UA, timeout=30):
    return urllib.request.urlopen(urllib.request.Request(url, headers=ua), timeout=timeout).read()


def treasury_10y(day):
    """(rate, source_url, as_of) for the 10-year par yield on `day` or the latest session before it."""
    url = TREASURY.format(year=day.year)
    rows = list(csv.DictReader(io.StringIO(_get(url).decode("utf-8", "replace"))))
    want = day.strftime("%m/%d/%Y")
    rows = [r for r in rows if r.get("Date") and r.get("10 Yr")]
    on = [r for r in rows if r["Date"] == want]
    row = on[0] if on else max(rows, key=lambda r: datetime.datetime.strptime(r["Date"], "%m/%d/%Y"))
    as_of = datetime.datetime.strptime(row["Date"], "%m/%d/%Y").date()
    if as_of > day:
        raise SystemExit(f"Treasury curve has a row after the record date ({as_of}); rerun with a later date")
    return float(row["10 Yr"]) / 100, url, as_of.isoformat()


def damodaran_erp():
    """The latest implied equity risk premium row from Damodaran's monthly workbook."""
    book = zipfile.ZipFile(io.BytesIO(_get(ERP_URL)))
    shared = []
    if "xl/sharedStrings.xml" in book.namelist():
        for si in ET.fromstring(book.read("xl/sharedStrings.xml")).findall(NS + "si"):
            shared.append("".join(t.text or "" for t in si.iter(NS + "t")))
    sheet = ET.fromstring(book.read("xl/worksheets/sheet1.xml"))
    rows = []
    for row in sheet.iter(NS + "row"):
        cells = {}
        for c in row.findall(NS + "c"):
            v = c.find(NS + "v")
            if v is None or v.text is None:
                continue
            col = re.match(r"[A-Z]+", c.get("r")).group(0)
            cells[col] = shared[int(v.text)] if c.get("t") == "s" else v.text
        if cells:
            rows.append(cells)
    header = rows[0]
    col = {v: k for k, v in header.items()}
    last = None
    for r in rows[1:]:
        if "ERP (T12m)" in col and re.fullmatch(r"-?\d*\.?\d+(?:[eE]-?\d+)?", (r.get(col["ERP (T12m)"]) or "")):
            last = r
    if last is None:
        raise SystemExit("no ERP (T12m) row found in ERPbymonth.xlsx")
    num = lambda key: float(last[col[key]]) if key in col and last.get(col[key]) else None
    label_serial = last.get("A")
    label = (datetime.date(1899, 12, 30) + datetime.timedelta(days=int(float(label_serial)))).isoformat() if label_serial else None
    return {
        "value": num("ERP (T12m)"),
        "alternatives": {"t12m_sustainable_payout": num("ERP (T12 m with sustainable payout)"),
                         "smoothed": num("ERP (Smoothed)"), "normalized": num("ERP (Normalized)"),
                         "net_cash_yield": num("ERP (Net Cash Yield)")},
        "row_sp500": num("S&P 500"), "row_tbond_rate": num("T.Bond Rate"), "row_label": label,
        "source_url": ERP_URL,
    }


def forecast(symbol):
    """The analysts' consensus target for `symbol`, or None when the page has none (an ETF)."""
    path = symbol.replace("/", ".").lower()
    url = f"https://stockanalysis.com/stocks/{path}/forecast/"
    try:
        html = _get(url).decode("utf-8", "replace")
    except Exception as e:
        print(f"{symbol}: forecast page unavailable ({type(e).__name__}: {e})", file=sys.stderr)
        return None
    text = re.sub(r"<(script|style).*?</\1>", "", html, flags=re.S)
    text = re.sub(r"<!--.*?-->", "", text, flags=re.S)
    cells = [c.strip() for c in re.sub(r"[ \t\r]+", " ", re.sub(r"<[^>]+>", "|", text)).split("|")]
    cells = [c for c in cells if c]
    joined = "|".join(cells)
    m = re.search(r"According to ([\d,]+) analysts? polled by ([^,|]+),[^|]*?consensus rating of \"([^\"]+)\""
                  r" and an average price target of \$([\d,]+(?:\.\d+)?)", joined)
    if not m:
        return None
    out = {"analysts": int(m.group(1).replace(",", "")), "polled_by": m.group(2).strip(),
           "consensus": m.group(3), "target_mean": float(m.group(4).replace(",", "")), "source_url": url}
    if "Median" in cells and "High" in cells:
        i = cells.index("Median")
        if cells[i + 1:i + 3] == ["High", "Price"]:
            money = lambda s: float(s.replace("$", "").replace(",", "")) if re.fullmatch(r"\$[\d,.]+", s or "") else None
            out["target_low"], out["target_mean"], out["target_median"], out["target_high"] = (
                money(cells[i + 3]), money(cells[i + 4]), money(cells[i + 5]), money(cells[i + 6]))
    return out


def main():
    positions = json.loads((SRC / "positions.json").read_text(encoding="utf-8"))
    quotes = {q["symbol"]: q for q in json.loads((SRC / "quotes-current.json").read_text(encoding="utf-8"))["quotes"]}
    newest = max(q["provider_update_at_utc"] for q in quotes.values())
    day = datetime.date.fromisoformat(newest[:10])
    rf, rf_url, rf_as_of = treasury_10y(day)
    erp = damodaran_erp()
    targets = []
    for i in positions["instruments"]:
        sym = i["symbol"]
        if sym not in quotes:
            continue
        f = forecast(sym)
        time.sleep(1.0)
        if not f:
            print(f"{sym}: no analyst target published", file=sys.stderr)
            continue
        targets.append({"symbol": sym, "price_at_record": quotes[sym]["price"], "quote_time_utc": quotes[sym]["provider_update_at_utc"],
                        "source": "stockanalysis.com forecast page; consensus polled by S&P Global",
                        "retrieved_at_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), **f})
    record = {
        "record_date": day.isoformat(),
        "recorded_at_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "inputs": {
            "risk_free_rate": {"value": f"{rf:.6f}".rstrip("0").rstrip("."), "as_of": rf_as_of,
                               "source": "U.S. Department of the Treasury, Daily Treasury Par Yield Curve Rates, 10 Yr",
                               "source_url": rf_url},
            "market_risk_premium": {
                "value": f"{erp['value']:.6f}".rstrip("0").rstrip("."),
                "source": "Damodaran, Implied Equity Risk Premiums by month (ERPbymonth.xlsx), latest row, column \"ERP (T12m)\"",
                "source_url": erp["source_url"],
                "row_label_in_file": erp["row_label"], "row_sp500": erp["row_sp500"], "row_tbond_rate": erp["row_tbond_rate"],
                "alternatives": erp["alternatives"],
                "note": ("The workbook's own month label is carried through unchanged. Its S&P 500 level and T.Bond rate "
                         "match the record date's market, so the row is read as the month of the record date."),
            },
            "market": "SPY",
            "formula": "CAPM expected return = risk-free rate + beta x market risk premium; beta from tools/risk.py (PR #26).",
        },
        "targets": targets,
    }
    doc = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else {"schema": "club-projections.v1", "records": []}
    if doc.get("schema") != "club-projections.v1":
        raise SystemExit(f"{OUT} has an unexpected schema; move it aside")
    doc["records"] = [r for r in doc["records"] if r["record_date"] != record["record_date"]] + [record]
    doc["records"].sort(key=lambda r: r["record_date"])
    doc["method"] = ("One dated record per run. build.py computes the implied return from each target and the CAPM expected "
                     "return per holding and for the portfolio (market-value weighted), then compares each record with the "
                     "price and dividends since its date.")
    OUT.write_text(json.dumps(doc, indent=1), encoding="utf-8")
    print(f"recorded {len(targets)} analyst targets for {record['record_date']} in {OUT}; "
          f"risk-free {rf:.4%} ({rf_as_of}), market risk premium {erp['value']:.4%}")


if __name__ == "__main__":
    main()
