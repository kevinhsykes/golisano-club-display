"""Save the two inputs a CAPM expected return needs, with their dates and sources.

risk-free rate: the 13-week US Treasury bill, coupon-equivalent yield, from the Treasury's
own daily bill-rate file (the same series FRED republishes as DGS3MO).
market risk premium: Aswath Damodaran's implied equity risk premium for the S&P 500, the
"trailing 12 month, adjusted payout" figure on his Equity Risk Premiums page.

Run:  python3 tools/snapshot_rates.py
"""
import csv
import datetime
import io
import json
import re
import subprocess
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "source" / "rates.json"
UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120 Safari/537.36"
BILLS = ("https://home.treasury.gov/resource-center/data-chart-center/interest-rates/"
         "daily-treasury-rates.csv/2026/all?type=daily_treasury_bill_rates&field_tdr_date_value=2026&page&_format=csv")
DAMODARAN = "https://pages.stern.nyu.edu/~adamodar/New_Home_Page/home.htm"


def get(url, tries=3):
    """curl, because treasury.gov and FRED stall on Python's urllib from some networks."""
    last = ""
    for i in range(tries):
        r = subprocess.run(["curl", "-sS", "--http1.1", "--max-time", "40", "-A", UA, url],
                           capture_output=True, text=True)
        if r.returncode == 0 and r.stdout:
            return r.stdout
        last = r.stderr.strip() or "empty response"
        if i + 1 < tries:
            time.sleep(2 * (i + 1))
    raise SystemExit(f"{url}: {last}")


def risk_free():
    rows = list(csv.DictReader(io.StringIO(get(BILLS))))
    col = "13 WEEKS COUPON EQUIVALENT"
    dated = [(datetime.datetime.strptime(r["Date"], "%m/%d/%Y").date(), r[col]) for r in rows if r.get(col)]
    if not dated:
        raise SystemExit("Treasury bill file: no 13-week coupon-equivalent rows")
    date, value = max(dated)
    return {"value": f"{float(value) / 100:.6f}", "as_of": date.isoformat(),
            "source": "US Treasury, Daily Treasury Bill Rates, 13-week coupon-equivalent yield "
                      "(the series FRED publishes as DGS3MO)"}


def market_risk_premium():
    # The sentence is split by markup (<strong>, <span>), so strip tags and collapse spaces first.
    text = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", get(DAMODARAN)))
    m = re.search(r"Implied ERP on ([A-Z][a-z]+ \d{1,2}, \d{4}) = ([\d.]+)% \(Trailing 12 month, with adjusted payout\)", text)
    if not m:
        raise SystemExit("Damodaran page: implied ERP sentence not found")
    return {"value": f"{float(m.group(2)) / 100:.6f}", "as_of": m.group(1),
            "source": "Aswath Damodaran, NYU Stern, Implied Equity Risk Premiums page (home.htm), "
                      "trailing 12 months with adjusted payout"}


def main():
    now = datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0)
    out = {"schema": "club-rates.v1", "retrieved_at_utc": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
           "risk_free": risk_free(), "market_risk_premium": market_risk_premium()}
    OUT.write_text(json.dumps(out, indent=1), encoding="utf-8")
    print(f"risk-free {out['risk_free']['value']} ({out['risk_free']['as_of']}), "
          f"MRP {out['market_risk_premium']['value']} ({out['market_risk_premium']['as_of']})")
    print(f"wrote {OUT}")


if __name__ == "__main__":
    main()
