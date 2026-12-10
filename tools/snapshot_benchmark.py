"""Write data/source/benchmark-spy.json: what the S&P 500 benchmark (SPY) holds, from State Street.

Two public files from the fund's issuer, State Street Global Advisors:
  - the SPY fund page's "Sector Breakdown" (GICS sector weights, with its as-of date);
  - the daily holdings file (holdings-daily-us-en-spy.xlsx): each constituent's weight.
The pages use these for sector coverage (S&P 500 sector weights against the club's) and for look-through:
the club owns about 42% SPY, so it also owns a slice of every company in it. Only public fund data is stored:
the 11 sector weights, and constituent weights for symbols the club has held plus the 25 largest.

Standard library only (the .xlsx is a zip of XML). Run:  python3 tools/snapshot_benchmark.py
"""
import datetime
import html
import io
import json
import re
import sys
import urllib.request
import zipfile
import xml.etree.ElementTree as ET
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from holdings import symbols_ever  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "source" / "benchmark-spy.json"
PAGE = "https://www.ssga.com/us/en/intermediary/etfs/state-street-spdr-sp-500-etf-trust-spy"
XLSX = "https://www.ssga.com/us/en/intermediary/library-content/products/fund-data/etfs/us/holdings-daily-us-en-spy.xlsx"
UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/120 Safari/537.36"}
GICS = ["Information Technology", "Health Care", "Financials", "Consumer Discretionary", "Communication Services",
        "Industrials", "Consumer Staples", "Energy", "Utilities", "Real Estate", "Materials"]


def get(url):
    return urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=30).read()


def parse_sectors(page_html):
    """{"as_of": "YYYY-MM-DD", "weights": {sector: percent string}} from the fund page's hidden JSON."""
    s = html.unescape(page_html)
    m = re.search(r'id="fund-sector-breakdown" value="(\{.*?\})"\s*/?>', s, re.S)
    if not m:
        raise ValueError("sector breakdown not found on the fund page")
    doc = json.loads(m.group(1))
    weights = {a["name"]["value"]: a["weight"]["originalValue"] for a in doc["attrArray"]}
    unknown = set(weights) - set(GICS)
    if unknown:
        raise ValueError(f"sector names that are not GICS sectors: {sorted(unknown)}")
    as_of = datetime.datetime.strptime(doc["asOfDateSimple"], "%b %d %Y").date().isoformat()
    return {"as_of": as_of, "weights": weights}


def parse_holdings(xlsx_bytes):
    """{"as_of": "YYYY-MM-DD", "weights": {ticker: percent float}} from the daily holdings workbook."""
    z = zipfile.ZipFile(io.BytesIO(xlsx_bytes))
    ns = {"a": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
    shared = []
    if "xl/sharedStrings.xml" in z.namelist():
        for si in ET.fromstring(z.read("xl/sharedStrings.xml")).findall("a:si", ns):
            shared.append("".join(t.text or "" for t in si.iter(f"{{{ns['a']}}}t")))
    sheet = ET.fromstring(z.read("xl/worksheets/sheet1.xml"))
    rows = []
    for r in sheet.iter(f"{{{ns['a']}}}row"):
        row = {}
        for c in r.findall("a:c", ns):
            col = re.match(r"[A-Z]+", c.get("r")).group(0)
            v = c.find("a:v", ns)
            is_ = c.find("a:is", ns)
            val = (shared[int(v.text)] if c.get("t") == "s" else v.text) if v is not None else ("".join(t.text or "" for t in is_.iter(f"{{{ns['a']}}}t")) if is_ is not None else None)
            row[col] = val
        rows.append(row)
    as_of = next((r.get("B") for r in rows if (r.get("A") or "").startswith("Holdings")), "")
    m = re.search(r"(\d{2}-[A-Za-z]{3}-\d{4})", as_of or "")
    head = next(i for i, r in enumerate(rows) if r.get("A") == "Name" and r.get("B") == "Ticker")
    cols = {v: k for k, v in rows[head].items()}
    weights = {}
    for r in rows[head + 1:]:
        t, w = r.get(cols["Ticker"]), r.get(cols["Weight"])
        if t and w not in (None, "", "-"):
            weights[t.strip()] = float(w)
    return {"as_of": datetime.datetime.strptime(m.group(1), "%d-%b-%Y").date().isoformat() if m else None, "weights": weights}


def main():
    positions = json.loads((ROOT / "data" / "source" / "positions.json").read_text(encoding="utf-8"))
    sectors = parse_sectors(get(PAGE).decode("utf-8", "replace"))
    hold = parse_holdings(get(XLSX))
    ours = {s.replace("/", ".") for s in symbols_ever(positions)}
    top = sorted(hold["weights"].items(), key=lambda kv: -kv[1])[:25]
    keep = {t: w for t, w in hold["weights"].items() if t in ours} | dict(top)
    doc = {"schema": "benchmark-spy.v1", "retrieved_at_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
           "fund": "SPY (State Street SPDR S&P 500 ETF Trust)",
           "sectors": {**sectors, "source": "State Street Global Advisors, SPY fund page, Sector Breakdown", "source_url": PAGE},
           "holdings": {"as_of": hold["as_of"], "count": len(hold["weights"]),
                        "weights": dict(sorted(keep.items(), key=lambda kv: -kv[1])),
                        "source": "State Street Global Advisors, SPY daily holdings file", "source_url": XLSX},
           "note": "Percent of the fund. Sector names are the 11 GICS sectors."}
    OUT.write_text(json.dumps(doc, indent=1) + "\n", encoding="utf-8")
    print(f"wrote {OUT}: {len(sectors['weights'])} sectors as of {sectors['as_of']}, {len(keep)} constituent weights as of {hold['as_of']}")


if __name__ == "__main__":
    main()
